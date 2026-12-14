"""Merge duplicate categories in one user's partition — owner-run, dry run by default.

Before 2026-12-14 two first loads at once could each seed the starter set, so some starter
categories appeared twice (fixed in ``adapters.dynamo._ensure_starter_categories``). Which
copies merge, and what moves where, is decided by ``core.category_dedupe.plan_dedupe``
(unit-tested); this script reads the partition, prints that plan and, when told to with the
fingerprint it printed, carries it out.

Safeguards, in order:
  1. The caller must be in the Ledgerly account (ADR-010), via the ``ledgerly-dev`` profile.
  2. Only ``ledgerly-dev`` or ``ledgerly-prod`` can be named with ``--table``.
  3. Without ``--execute`` nothing is written. With it, ``--selection`` must equal the
     fingerprint the dry run printed (a hash of every change), so nothing runs on a plan
     nobody looked at.
  4. Before any change, every item the plan touches is written to a JSON manifest in the temp
     directory (outside the repo). The table also has point-in-time recovery (35 days).
  5. Each duplicate is archived and its rules moved first, then the script waits six minutes
     (keep it above the categorizer's 5-minute and the Plaid sync's 3-minute Lambda timeouts)
     so a run already in flight finishes. Then its transactions and budgets move,
     and it is deleted last, only if a fresh read shows nothing pointing at it and nothing
     was skipped; otherwise it stays (archived), the script says which items, and running it
     again finishes the job. Every write is conditional on the item still being as it was read.
  6. Copies are matched by name alone, so two same-name categories the owner made merge too.
     The dry run lists, per name, which copy stays and which merge in: read it first.

Find the sub: without ``--sub`` the script lists each partition that has duplicates (it reads
category items only and changes nothing).

    AWS_PROFILE=ledgerly-dev python -m ops.dedupe_categories --table ledgerly-prod
    AWS_PROFILE=ledgerly-dev python -m ops.dedupe_categories --table ledgerly-prod --sub <sub>
    AWS_PROFILE=ledgerly-dev python -m ops.dedupe_categories --table ledgerly-prod --sub <sub> \
        --execute --selection <fingerprint from the dry run>

Run from ``backend/``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from core.categories import STATUS_ARCHIVED
from core.category_dedupe import CAT, TXN, DedupeBlockedError, name_key, orphans, plan_dedupe
from core.transfers import KIND_TRANSFER

LEDGERLY_ACCOUNT = "816020558700"
TABLES = ("ledgerly-dev", "ledgerly-prod")
# Longer than the categorizer Lambda's 5-minute timeout (and the Plaid sync's 3): a run that
# read the category list before the duplicate was archived has finished by the time it moves.
SETTLE_SECONDS = 360


def _read_partition(table, sub: str) -> list[dict]:
    items: list[dict] = []
    # Strongly consistent: the check afterwards must not see items already changed.
    kwargs = {"KeyConditionExpression": Key("pk").eq(f"USER#{sub}"), "ConsistentRead": True}
    while True:
        page = table.query(**kwargs)
        items.extend(page.get("Items", []))
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def _partitions_with_duplicates(table) -> dict[str, dict[str, int]]:
    names: dict[str, Counter] = defaultdict(Counter)
    kwargs = {"FilterExpression": Attr("sk").begins_with(CAT),
              "ProjectionExpression": "pk, #n, #k", "ExpressionAttributeNames":
              {"#n": "name", "#k": "kind"}}
    while True:
        page = table.scan(**kwargs)
        for item in page.get("Items", []):
            if item.get("kind") != KIND_TRANSFER:
                names[item["pk"]][name_key(item.get("name", ""))] += 1
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return {pk: {n: c for n, c in counts.items() if c > 1}
            for pk, counts in sorted(names.items()) if any(c > 1 for c in counts.values())}


def _conditional(write) -> bool:
    """Run one conditional write; False if the item was no longer as it was read."""
    try:
        write()
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False


def _execute(table, sub: str, items: list[dict], plan,
             settle_seconds: int = SETTLE_SECONDS) -> list[str]:
    """Carry the plan out; return the keys that changed underneath it and were skipped."""
    pk = f"USER#{sub}"
    by_sk = {i["sk"]: i for i in items}
    skipped: list[str] = []

    def _delete_budget(sk: str) -> bool:  # only if the owner hasn't changed it since the read
        return _conditional(lambda: table.delete_item(
            Key={"pk": pk, "sk": sk}, ConditionExpression="amountCents = :a",
            ExpressionAttributeValues={":a": by_sk[sk]["amountCents"]}))

    def _move(keys: list[str]) -> None:  # re-point rows at the kept copy
        for sk in keys:
            dup = by_sk[sk]["categoryId"]
            keeper = plan.merges[dup]
            update, values = "SET categoryId = :k", {":k": keeper, ":d": dup}
            if sk.startswith(TXN) and "gsi1pk" in by_sk[sk]:
                update += ", gsi1pk = :g"
                values[":g"] = f"{pk}#CAT#{keeper}"
            if not _conditional(lambda sk=sk, update=update, values=values: table.update_item(
                    Key={"pk": pk, "sk": sk}, UpdateExpression=update,
                    ConditionExpression="categoryId = :d", ExpressionAttributeValues=values)):
                skipped.append(sk)

    for sk in plan.categories:  # 1. archive: the categorizer's model stops filing into it
        if not _conditional(lambda sk=sk: table.update_item(
                Key={"pk": pk, "sk": sk}, UpdateExpression="SET #s = :a",
                ConditionExpression="attribute_exists(sk)",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":a": STATUS_ARCHIVED})):
            skipped.append(sk)
    # Rules too, before the wait: the categorizer's rule path files into a rule's category
    # whatever its status, so a rule left on the copy would keep feeding it.
    _move(plan.rules)

    # A categorizer or sync run already in flight read the category list before the archive
    # and may still file into a duplicate; new runs no longer see it. Let those runs finish.
    print(f"Archived the duplicates; waiting {settle_seconds}s for in-flight runs to finish.")
    time.sleep(settle_seconds)

    _move(plan.transactions)  # 2. transactions

    for old, new in plan.budget_moves:  # 3. budgets: copy to the kept copy, then drop
        item = {**by_sk[old], "sk": new, "categoryId": plan.merges[by_sk[old]["categoryId"]]}
        if not _conditional(lambda item=item: table.put_item(
                Item=item, ConditionExpression="attribute_not_exists(sk)")):
            skipped.append(new)
            continue
        if not _delete_budget(old):
            skipped.append(old)
    for sk in plan.budget_drops:
        if not _delete_budget(sk):
            skipped.append(sk)

    # 4. the duplicate itself, last, and only once nothing points at it any more: a
    # categorizer run already in flight can still file a row into it after step 2.
    after = _read_partition(table, sub)
    pointing = {i.get("categoryId") for i in after if not i["sk"].startswith(CAT)}
    for dup in sorted(plan.merges):
        if dup in pointing or skipped:
            continue  # keep it (archived) so a re-run can still merge what is left
        # Still archived, as step 1 left it: a copy the owner restored meanwhile stays.
        if not _conditional(lambda dup=dup: table.delete_item(
                Key={"pk": pk, "sk": CAT + dup}, ConditionExpression="#s = :a",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":a": STATUS_ARCHIVED})):
            skipped.append(CAT + dup)
    return skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--table", default=TABLES[0], choices=TABLES)
    parser.add_argument("--sub", help="Cognito sub whose partition to clean (omit to list)")
    parser.add_argument("--execute", action="store_true", help="actually change the data")
    parser.add_argument("--selection", help="fingerprint from the dry run (required to execute)")
    parser.add_argument("--settle-seconds", type=int, default=SETTLE_SECONDS,
                        help=argparse.SUPPRESS)  # tests only
    parser.add_argument("--manifest-dir", default=tempfile.gettempdir(),
                        help="where the before-change manifest goes (default: the temp dir)")
    args = parser.parse_args(argv)

    account = boto3.client("sts").get_caller_identity()["Account"]
    if account != LEDGERLY_ACCOUNT:
        print(f"REFUSED: credentials are for account {account}, not Ledgerly "
              f"({LEDGERLY_ACCOUNT}). Use AWS_PROFILE=ledgerly-dev.")
        return 2

    table = boto3.resource("dynamodb").Table(args.table)
    if not args.sub:
        found = _partitions_with_duplicates(table)
        print(json.dumps(found, indent=2) if found else "No duplicate categories found.")
        if found:
            print("\nRe-run with --sub <the part after USER#> to see the plan for one.")
        return 0

    items = _read_partition(table, args.sub)
    try:
        plan = plan_dedupe(items)
    except DedupeBlockedError as err:
        print(f"BLOCKED: {err}")
        return 3

    print(json.dumps({"table": args.table, "sub": args.sub, "partitionItems": len(items),
                      **plan.summary()}, indent=2))
    for group in plan.groups:
        print(f"  {group['name']}: keep {group['keep']}; merge in "
              + ", ".join(group["remove"]))
    if orphans(items):
        print(f"Note: {len(orphans(items))} rows already point at a category that no longer "
              "exists; this script does not change them.")
    if not plan.merges:
        print("Nothing to merge.")
        return 0
    if not args.execute:
        print(f"\nDry run: nothing changed. To merge, re-run with --execute "
              f"--selection {plan.digest}")
        return 0
    if args.selection != plan.digest:
        print(f"REFUSED: --selection {args.selection} but the plan is now {plan.digest}. "
              f"Re-run the dry run and review it.")
        return 2

    touched = set(plan.categories) | set(plan.transactions) | set(plan.rules) \
        | {old for old, _ in plan.budget_moves} | set(plan.budget_drops)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    manifest = Path(args.manifest_dir) / f"category-dedupe-{stamp}.json"
    fd = os.open(manifest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump([i for i in items if i["sk"] in touched], fh, default=str, indent=1)
    print(f"Manifest of the {len(touched)} items written to {manifest}")

    skipped = _execute(table, args.sub, items, plan, args.settle_seconds)
    after = _read_partition(table, args.sub)
    try:
        left = set(plan_dedupe(after).merges)
    except DedupeBlockedError as err:  # a budget was set on a copy during the run
        print(f"Check afterwards is blocked: {err}")
        left = {c["sk"][len(CAT):] for c in after
                if c["sk"].startswith(CAT) and c["sk"][len(CAT):] in plan.merges}
    still_on = sorted(i["sk"] for i in after
                      if i.get("categoryId") in left and not i["sk"].startswith(CAT))
    print(f"Removed {len(set(plan.merges) - left)} of {len(plan.merges)} duplicate categories. "
          f"Kept (archived) because something still uses them: {len(left)}; skipped because "
          f"they changed during the run: {len(skipped)}")
    stranded = sorted(set(orphans(after)) - set(orphans(items)))
    if stranded:
        print(f"WARNING: {len(stranded)} rows now point at a removed category (the manifest "
              "has the removed copies):")
    for sk in skipped + still_on + stranded:
        print(f"  {sk}")
    if left or skipped:
        print("Run the dry run again: it plans what is left.")
    return 0 if not left and not skipped and not stranded else 1

if __name__ == "__main__":
    sys.exit(main())
