"""DynamoDB persistence adapters (boto3).

This is the AWS-facing seam. `core/` stays free of AWS imports so it can be unit-tested in
isolation; the boto3 dependency is quarantined here. Keys follow architecture §2.4:
every item is `pk = USER#<sub>`; settings live at `sk = PROFILE`.
"""
from __future__ import annotations

import os
import time
from datetime import date
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

from core.budgets import budget_prefix, budget_sk, budget_view, new_budget
from core.categories import (
    STATUS_ACTIVE,
    category_view,
    clean_name,
    new_category,
    next_sort_order,
    starter_categories,
    validate_status,
)
from core.categorize import Decision
from core.cycles import plan_cadence_change, today_utc
from core.imports import (
    STATUS_FAILED,
    TERMINAL_STATUSES,
    import_view,
    new_import,
    new_sync_import,
)
from core.merchant_rules import rule_sk
from core.plaid_items import plaid_item_sk, plaid_txn_pointer_sk
from core.plaid_normalize import SOURCE_FIELDS, STICKY_SOURCE_FIELDS
from core.settings import default_profile, settings_view
from core.transactions import (
    OWNER_SET_STATUSES,
    gsi1_keys,
    gsi2_keys,
    txn_sk,
    txn_view,
)
from core.transfers import (
    KIND_SPEND,
    KIND_TRANSFER,
    TRANSFER_CATEGORY_ID,
    transfer_category_item,
)

_TABLE_NAME = os.environ["TABLE_NAME"]
_dynamodb = boto3.resource(
    "dynamodb",
    config=Config(retries={"max_attempts": 3, "mode": "standard"}),
)
_table = _dynamodb.Table(_TABLE_NAME)


def _pk(sub: str) -> str:
    return f"USER#{sub}"


def _cat_sk(category_id: str) -> str:
    return f"CAT#{category_id}"


def _import_sk(import_id: str) -> str:
    return f"IMPORT#{import_id}"


def get_or_create_settings(sub: str) -> dict:
    """AP #1 — GetItem PROFILE, creating the default on first login.

    Idempotent: the create is a conditional put, so a concurrent first-login race resolves
    to a single profile (the loser re-reads the winner's item).
    """
    key = {"pk": _pk(sub), "sk": "PROFILE"}

    existing = _table.get_item(Key=key).get("Item")
    if existing:
        return settings_view(existing)

    item = {**key, **default_profile()}
    try:
        _table.put_item(Item=item, ConditionExpression="attribute_not_exists(pk)")
        return settings_view(item)
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        # Lost the race — return whatever the winner wrote.
        winner = _table.get_item(Key=key).get("Item", item)
        return settings_view(winner)


def update_cadence(sub: str, *, kind: str, anchor: str | None = None) -> dict:
    """AP #1 (write) — apply a cadence change to the PROFILE (FR-4.2).

    The change is planned in pure core (`plan_cadence_change`): it takes effect from the next
    cycle and never rewrites past cycles. We read the current cadences, compute the new list,
    and persist it. `anchor` is an ISO date string (required for biweekly).
    """
    key = {"pk": _pk(sub), "sk": "PROFILE"}
    profile = _table.get_item(Key=key).get("Item")
    if not profile:  # ensure the PROFILE exists before mutating it
        get_or_create_settings(sub)
        profile = _table.get_item(Key=key).get("Item")

    anchor_date = date.fromisoformat(anchor) if anchor else None
    new_cadences = plan_cadence_change(
        profile["cadences"], kind=kind, anchor=anchor_date, today=today_utc()
    )
    updated = _table.update_item(
        Key=key,
        UpdateExpression="SET cadences = :c",
        ExpressionAttributeValues={":c": new_cadences},
        ReturnValues="ALL_NEW",
    )["Attributes"]
    return settings_view(updated)


def _ensure_starter_categories(sub: str) -> None:
    """Seed the starter category set once, on first run (FR-4.4).

    Ordering matters for durability: we write the starters *first*, then flip the
    `startersSeeded` flag. If the Lambda dies mid-seed, the flag stays unset and the next
    load simply retries. (The reverse order would strand the owner with no categories after
    a crash.)

    Two first loads at once are normal, not rare: the app asks for the categories and the
    dashboard summary in the same moment, and both read an unset flag. Each starter therefore
    has a fixed ID (``core.categories.starter_category_id``) and is written only if it is
    missing, so the second seed changes nothing. With fresh IDs both seeds landed and every
    starter showed up twice (prod, 2026-12-14; ``ops/dedupe_categories.py`` cleans that up).
    """
    get_or_create_settings(sub)  # PROFILE must exist to carry the flag
    key = {"pk": _pk(sub), "sk": "PROFILE"}
    if _table.get_item(Key=key).get("Item", {}).get("startersSeeded"):
        return  # already seeded

    for cat in starter_categories():
        try:
            _table.put_item(
                Item={"pk": _pk(sub), "sk": _cat_sk(cat["categoryId"]), **cat},
                ConditionExpression="attribute_not_exists(sk)",
            )
        except ClientError as err:
            if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            # Already written by a seed running alongside this one: keep that copy, since
            # the owner may already have renamed or archived it.

    _table.update_item(
        Key=key,
        UpdateExpression="SET startersSeeded = :t",
        ExpressionAttributeValues={":t": True},
    )


def list_categories(sub: str) -> list[dict]:
    """AP #2 — list all categories (active + archived), seeding starters on first run."""
    _ensure_starter_categories(sub)
    items = _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub)) & Key("sk").begins_with("CAT#")
    ).get("Items", [])
    views = [category_view(i) for i in items]
    return sorted(views, key=lambda c: (c["sortOrder"], c["name"]))


def create_category(sub: str, name: str) -> dict:
    """AP #3 (create) — add a category at the end of the sort order (FR-4.1)."""
    existing = _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub)) & Key("sk").begins_with("CAT#"),
        ProjectionExpression="sortOrder",
    ).get("Items", [])
    next_order = next_sort_order(i.get("sortOrder", 0) for i in existing)

    cat = new_category(name, sort_order=next_order)  # validates the name (raises ValueError)
    item = {"pk": _pk(sub), "sk": _cat_sk(cat["categoryId"]), **cat}
    _table.put_item(Item=item, ConditionExpression="attribute_not_exists(sk)")
    return category_view(item)


def update_category(
    sub: str, category_id: str, *, name: str | None = None, status: str | None = None
) -> dict | None:
    """AP #3 (rename/archive) — update a category in place (FR-4.1).

    Returns the updated view, or None if the category doesn't exist. Archiving only flips
    the status this slice; transaction reassignment (FR-4.5) is wired in Slice 7.
    """
    sets: dict[str, object] = {}
    if name is not None:
        sets["name"] = clean_name(name)
    if status is not None:
        sets["status"] = validate_status(status)
    if not sets:
        raise ValueError("nothing to update: provide name and/or status")

    expr = "SET " + ", ".join(f"#{k} = :{k}" for k in sets)
    try:
        updated = _table.update_item(
            Key={"pk": _pk(sub), "sk": _cat_sk(category_id)},
            UpdateExpression=expr,
            ConditionExpression="attribute_exists(sk)",
            ExpressionAttributeNames={f"#{k}": k for k in sets},
            ExpressionAttributeValues={f":{k}": v for k, v in sets.items()},
            ReturnValues="ALL_NEW",
        )["Attributes"]
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return None  # no such category
        raise
    return category_view(updated)


# --- imports & transactions (Slice 4, FR-2) --------------------------------------------

# Cap how many per-row errors we persist on the import record: counts are authoritative
# (FR-2.5), a sample of errors is enough for the owner, and it keeps the item well under
# DynamoDB's 400 KB limit on a pathological all-bad file.
_MAX_STORED_ERRORS = 50


def create_import(
    sub: str, import_id: str, *, filename: str, account_label: str, account_id: str,
    object_key: str, created_at: str,
) -> dict:
    """AP 11 (write) — record a pending import before the file is uploaded.

    The item is created here so the UI can immediately poll it (AP 11); the import Lambda
    advances it once the S3 upload fires. `import_id` is generated by the caller (a ULID) so
    the S3 object key and the DynamoDB record share one id.
    """
    item = {
        "pk": _pk(sub),
        "sk": _import_sk(import_id),
        "objectKey": object_key,
        **new_import(
            import_id, filename=filename, account_label=account_label,
            account_id=account_id, created_at=created_at,
        ),
    }
    _table.put_item(Item=item, ConditionExpression="attribute_not_exists(sk)")
    return import_view(item)


def get_import(sub: str, import_id: str) -> dict | None:
    """AP 11 (read) — fetch one import for status polling. None if it doesn't exist."""
    item = _table.get_item(Key={"pk": _pk(sub), "sk": _import_sk(import_id)}).get("Item")
    return import_view(item) if item else None


def get_import_raw(sub: str, import_id: str) -> dict | None:
    """The stored import item (with key/internal attributes) — for the import Lambda."""
    return _table.get_item(Key={"pk": _pk(sub), "sk": _import_sk(import_id)}).get("Item")


def list_imports(sub: str, limit: int = 20) -> list[dict]:
    """AP 11 — recent imports, newest first (ULID sort key + reverse scan)."""
    items = _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub)) & Key("sk").begins_with("IMPORT#"),
        ScanIndexForward=False,
        Limit=limit,
    ).get("Items", [])
    return [import_view(i) for i in items]


def set_import_status(
    sub: str, import_id: str, status: str, *,
    added: int | None = None, duplicate: int | None = None, failed: int | None = None,
    errors: list[dict] | None = None,
    modified: int | None = None, removed: int | None = None,
) -> None:
    """AP 11 (write) — advance an import's status and (when finishing) its counts.

    `status` is a DynamoDB reserved word, so it goes through an expression-attribute name.
    """
    assignments = ["#status = :status"]
    values: dict[str, object] = {":status": status}
    for field, val in (("added", added), ("duplicate", duplicate), ("failed", failed),
                       ("modified", modified), ("removed", removed)):
        if val is not None:
            assignments.append(f"{field} = :{field}")
            values[f":{field}"] = val
    if errors is not None:
        assignments.append("errors = :errors")
        values[":errors"] = errors[:_MAX_STORED_ERRORS]

    _table.update_item(
        Key={"pk": _pk(sub), "sk": _import_sk(import_id)},
        UpdateExpression="SET " + ", ".join(assignments),
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues=values,
    )


def fail_unfinished_import(sub: str, import_id: str, message: str) -> bool:
    """Mark an import ``failed`` unless it already reached a terminal status.

    For the case where the worker never got to report its own outcome (it timed out or
    crashed on every attempt). True if the import was marked; False if it had already
    finished or does not exist - a finished import is never overwritten.
    """
    names = {"#status": "status"}
    values: dict[str, object] = {":failed": STATUS_FAILED, ":errors": [{"error": message}]}
    not_terminal = []
    for i, status in enumerate(TERMINAL_STATUSES):
        values[f":t{i}"] = status
        not_terminal.append(f"#status <> :t{i}")
    try:
        _table.update_item(
            Key={"pk": _pk(sub), "sk": _import_sk(import_id)},
            UpdateExpression="SET #status = :failed, errors = :errors",
            ConditionExpression="attribute_exists(sk) AND " + " AND ".join(not_terminal),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def claim_file(sub: str, file_hash: str, import_id: str) -> bool:
    """AP 12 — file-level idempotency (FR-2.2). True if this import may proceed; False if
    the exact file was already imported under a *different* import.

    The claim is a conditional put on `FILEHASH#<sha256>` recording the claiming importId.
    If the put loses (the hash exists), we compare owners: the same importId means the import
    Lambda is re-running after a crash/redelivery (architecture §3.1) — return True so it
    resumes (the transaction conditional puts make the replay harmless); a different importId
    is a genuine re-upload — return False.
    """
    try:
        _table.put_item(
            Item={
                "pk": _pk(sub),
                "sk": f"FILEHASH#{file_hash}",
                "type": "FILEHASH",
                "importId": import_id,
            },
            ConditionExpression="attribute_not_exists(sk)",
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        existing = _table.get_item(
            Key={"pk": _pk(sub), "sk": f"FILEHASH#{file_hash}"}
        ).get("Item", {})
        return existing.get("importId") == import_id  # our own prior claim → resume


def put_transaction(sub: str, item_body: dict) -> bool:
    """AP 7 — row-level idempotency (FR-2.2). True if the transaction was added; False if it
    already existed (a re-import or overlapping export). Dedupe is key-equality on the
    natural key baked into `sk` (ADR-012).
    """
    item = {"pk": _pk(sub), "sk": txn_sk(item_body["date"], item_body["txnId"]), **item_body}
    try:
        _table.put_item(Item=item, ConditionExpression="attribute_not_exists(sk)")
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False  # already imported
        raise


# Single-page cap for the window query. Callers that must not miss rows (the recategorize
# backfill) compare their result count against this to detect a truncated page — pagination
# itself lands with filters/search in Slice 7 ([B-2]).
TXN_QUERY_LIMIT = 500


def query_transactions(
    sub: str, *, date_from: str, date_to: str, limit: int = TXN_QUERY_LIMIT
) -> list[dict]:
    """AP 6 — transactions in an inclusive date window, oldest first (`TXN#<date>#…`).

    The upper bound uses `TXN#<date_to>~`: '~' sorts after '#' and every digit, so the whole
    of `date_to` is captured regardless of the txnId suffix.

    Single-page (`Limit`) — enough for the basic list at slice-4 window sizes (a couple of
    months ≈ a few hundred items). Pagination for wide ranges lands with filters/search in
    Slice 7; until then callers should keep windows within a cycle or two.
    """
    items = _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub))
        & Key("sk").between(f"TXN#{date_from}", f"TXN#{date_to}~"),
        Limit=limit,
    ).get("Items", [])
    return [txn_view(i) for i in items]


# --- categorization (Slice 5, FR-3) ----------------------------------------------------


def list_category_choices(sub: str) -> list[dict]:
    """The owner's *active* categories as ``[{categoryId, name}]`` for the categorizer prompt.

    Read-only (no starter seeding — that's the API path's job): the categorizer maps against
    whatever categories exist. Archived categories are excluded — the model must not assign a
    transaction to a bucket the owner has retired.
    """
    items = _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub)) & Key("sk").begins_with("CAT#"),
        ProjectionExpression="categoryId, #n, #s, #k",
        ExpressionAttributeNames={"#n": "name", "#s": "status", "#k": "kind"},
    ).get("Items", [])
    return [
        {"categoryId": i["categoryId"], "name": i["name"]}
        for i in items
        if i.get("status", STATUS_ACTIVE) == STATUS_ACTIVE
        # The model never files into Transfers: only Plaid's own label does (ADR-017).
        and i.get("kind", KIND_SPEND) != KIND_TRANSFER
    ]


def ensure_transfer_category(sub: str) -> bool:
    """Create the system Transfers category if it is missing (ADR-017). True if it can be
    filed into now; False if the owner archived it, which stops new rows going there."""
    key = {"pk": _pk(sub), "sk": _cat_sk(TRANSFER_CATEGORY_ID)}
    try:
        _table.put_item(Item={**key, **transfer_category_item()},
                        ConditionExpression="attribute_not_exists(sk)")
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    existing = _table.get_item(Key=key, ProjectionExpression="#s",
                               ExpressionAttributeNames={"#s": "status"}).get("Item", {})
    return existing.get("status", STATUS_ACTIVE) == STATUS_ACTIVE


def get_rule(sub: str, normalized_merchant: str) -> dict | None:
    """AP 13 — the merchant rule for a normalized merchant, or None. The categorizer's
    free/fast path: a hit skips the LLM (FR-3.4). Empty this slice (rules land in Slice 7)."""
    return _table.get_item(Key={"pk": _pk(sub), "sk": rule_sk(normalized_merchant)}).get("Item")


def get_transaction(sub: str, date_str: str, txn_id: str) -> dict | None:
    """The stored transaction item (raw, with key attributes) — the categorizer reads the
    merchant/description to categorize and re-checks status for idempotency."""
    return _table.get_item(Key={"pk": _pk(sub), "sk": txn_sk(date_str, txn_id)}).get("Item")


def apply_categorization(sub: str, date_str: str, txn_id: str, decision: Decision) -> bool:
    """AP 10 (pipeline write) — persist a :class:`Decision` onto a transaction (FR-3).

    Sets category/status/confidence/needsReview and maintains the derived indexes: GSI1
    (category drill-down) present iff a category was assigned; GSI2 (review queue) present iff
    ``needsReview``. **Correction-preserving** (architecture §3.2): a conditional guard skips
    the write when the owner has already ``confirmed``/``corrected`` the txn, so a message
    replay (SQS at-least-once) can never clobber a human decision. Returns True if applied,
    False if the guard skipped it.

    The row must also **still exist**. A Plaid sync can delete a row (removed), move it (its
    date changed) or replace it (a pending charge posted) between the categorizer reading it
    and writing here. Without the existence check ``update_item`` would *create* an item at the
    old key holding only the category fields - a transaction with no ID, date or amount, which
    breaks every reader of that cycle. Returns False in that case too; the sync re-enqueues
    the row under its new key when it is still uncategorized.
    """
    sets: dict[str, object] = {
        "categoryId": decision.category_id,  # None → stored as NULL (uncategorized)
        "categoryStatus": decision.status,
        "confidence": Decimal(str(decision.confidence)),
        "needsReview": decision.needs_review,
    }
    removes: list[str] = []

    if decision.category_id is not None:
        sets.update(gsi1_keys(sub, decision.category_id, date_str, txn_id))
    else:
        removes += ["gsi1pk", "gsi1sk"]
    if decision.needs_review:
        sets.update(gsi2_keys(sub, date_str, txn_id))
    else:
        removes += ["gsi2pk", "gsi2sk"]

    names: dict[str, str] = {}
    values: dict[str, object] = {}
    set_parts: list[str] = []
    for i, (attr, val) in enumerate(sets.items()):
        names[f"#s{i}"] = attr
        values[f":s{i}"] = val
        set_parts.append(f"#s{i} = :s{i}")
    remove_parts: list[str] = []
    for i, attr in enumerate(removes):
        names[f"#r{i}"] = attr
        remove_parts.append(f"#r{i}")

    expr = "SET " + ", ".join(set_parts)
    if remove_parts:
        expr += " REMOVE " + ", ".join(remove_parts)

    # Guard: never overwrite an owner decision (confirmed/corrected). Absent status (shouldn't
    # happen — importer sets uncategorized) is also allowed through.
    names["#cs"] = "categoryStatus"
    values[":confirmed"] = OWNER_SET_STATUSES[0]
    values[":corrected"] = OWNER_SET_STATUSES[1]
    condition = (
        "attribute_exists(sk) AND "
        "(attribute_not_exists(#cs) OR (#cs <> :confirmed AND #cs <> :corrected))"
    )

    try:
        _table.update_item(
            Key={"pk": _pk(sub), "sk": txn_sk(date_str, txn_id)},
            UpdateExpression=expr,
            ConditionExpression=condition,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False  # owner already decided, or the row is gone — nothing to write
        raise


# --- budgets & dashboard (Slice 6, FR-4.3/FR-5) ----------------------------------------


def list_budgets(sub: str, cycle_id: str) -> list[dict]:
    """AP 4 — every budget set for one cycle, in one Query (the key is cycle-major, §2.4)."""
    items = _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub))
        & Key("sk").begins_with(budget_prefix(cycle_id)),
    ).get("Items", [])
    return [budget_view(i) for i in items]


def put_budget(sub: str, cycle_id: str, category_id: str, amount_cents: int) -> dict:
    """AP 5 — set (or overwrite) one category's budget for one cycle (FR-4.3).

    A plain put: budgets are a value the owner states, not an event log, so re-stating one is
    idempotent. Amounts differ freely from cycle to cycle because the cycle is part of the key.
    """
    body = new_budget(cycle_id, category_id, amount_cents)  # validates (raises ValueError)
    item = {"pk": _pk(sub), "sk": budget_sk(cycle_id, category_id), **body}
    _table.put_item(Item=item)
    return budget_view(item)


def delete_budget(sub: str, cycle_id: str, category_id: str) -> None:
    """Clear a budget (FR-4.3) — the item's *absence* is what "no target" means (§2.3), so
    unsetting deletes rather than storing a zero, which would read as a $0 target."""
    _table.delete_item(Key={"pk": _pk(sub), "sk": budget_sk(cycle_id, category_id)})


def first_transaction_date(sub: str) -> str | None:
    """The oldest transaction's date, or None when there are none (AP 15's lower bound).

    One Query, `Limit=1`, ascending — the sort key is date-ordered, so the first item found is
    the earliest. Bounds the cycle picker to cycles the owner actually has data for.
    """
    items = _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub)) & Key("sk").begins_with("TXN#"),
        ProjectionExpression="#d",
        ExpressionAttributeNames={"#d": "date"},
        Limit=1,
        ScanIndexForward=True,
    ).get("Items", [])
    return items[0]["date"] if items else None


# --- Plaid ingest (Slice 9, ADR-014) ---------------------------------------------------
#
# Plaid transactions are stored as ordinary `TXN#<date>#<txnId>` items (txnId = Plaid's
# transaction_id), each with a pointer `PLAIDTXN#<transaction_id>` → date, because Plaid's
# `removed` carries only an ID and `modified` may carry a new date. A row and its pointer are
# always written or deleted together in one DynamoDB transaction, so neither can exist
# without the other.

_client = _dynamodb.meta.client  # same serialization as the resource; needed for transactions

# What Ledgerly decided about a transaction, as opposed to what the bank reported. These
# survive a Plaid `modified`, a date change, and a pending charge posting.
_DECISION_FIELDS = ("categoryId", "categoryStatus", "confidence", "needsReview")
_GSI_FIELDS = ("gsi1pk", "gsi1sk", "gsi2pk", "gsi2sk")


def create_sync_import(
    sub: str, import_id: str, *, item_id: str, institution_name: str, created_at: str
) -> dict:
    """Record a pending Plaid sync so the UI can poll it like any import (AP 11)."""
    item = {
        "pk": _pk(sub),
        "sk": _import_sk(import_id),
        **new_sync_import(
            import_id, item_id=item_id, institution_name=institution_name, created_at=created_at
        ),
    }
    _table.put_item(Item=item, ConditionExpression="attribute_not_exists(sk)")
    return import_view(item)


def put_plaid_item(sub: str, item_body: dict) -> bool:
    """Store a newly linked Item. False if it already exists (a repeated exchange of the same
    public token returns the same Item — the existing record, and its cursor, are kept)."""
    item = {"pk": _pk(sub), "sk": plaid_item_sk(item_body["itemId"]), **item_body}
    try:
        _table.put_item(Item=item, ConditionExpression="attribute_not_exists(sk)")
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def set_plaid_item_accounts(
    sub: str, item_id: str, *, accounts: list[dict], institution_id: str,
    institution_name: str,
) -> None:
    """Fill in a linked Item's accounts (and its institution, where not already recorded).

    The record is written the moment the exchange succeeds, before the account list has been
    fetched; this completes it. The cursor is never touched here.
    """
    _table.update_item(
        Key={"pk": _pk(sub), "sk": plaid_item_sk(item_id)},
        UpdateExpression="SET accounts = :accounts, institutionId = :iid, institutionName = :iname",
        ConditionExpression="attribute_exists(sk)",
        ExpressionAttributeValues={
            ":accounts": accounts, ":iid": institution_id, ":iname": institution_name,
        },
    )


def get_plaid_item(sub: str, item_id: str) -> dict | None:
    """The stored Item record (raw, including the sync cursor), or None."""
    return _table.get_item(Key={"pk": _pk(sub), "sk": plaid_item_sk(item_id)}).get("Item")


def list_plaid_items(sub: str) -> list[dict]:
    """Every Item this user has linked (raw records)."""
    return _table.query(
        KeyConditionExpression=Key("pk").eq(_pk(sub)) & Key("sk").begins_with("PLAIDITEM#")
    ).get("Items", [])


def save_plaid_sync_state(
    sub: str, item_id: str, *, previous_cursor: str, cursor: str, accounts: list[dict],
    synced_at: str,
) -> bool:
    """Advance an Item's cursor after a sync's writes have all landed — and only then.

    Conditional on the cursor still being the one this sync started from. If another sync of
    the same Item got there first the write is skipped (returns False): every transaction
    write is idempotent, so the overlap is harmless, and the newer cursor must not be
    replaced by an older one.
    """
    try:
        _table.update_item(
            Key={"pk": _pk(sub), "sk": plaid_item_sk(item_id)},
            # A sync that got this far reached Plaid with a working login, so any error
            # recorded by an earlier failed sync (e.g. ITEM_LOGIN_REQUIRED) no longer holds.
            # Cleared only when this sync wins the cursor race; if a concurrent sync wins
            # instead, a stale error can linger until the next sync - self-healing, accepted.
            UpdateExpression="SET #c = :cursor, accounts = :accounts, lastSyncedAt = :at "
                             "REMOVE errorCode, errorAt",
            ConditionExpression="#c = :previous",
            ExpressionAttributeNames={"#c": "cursor"},
            ExpressionAttributeValues={
                ":cursor": cursor,
                ":previous": previous_cursor,
                ":accounts": accounts,
                ":at": synced_at,
            },
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def set_plaid_item_error(sub: str, item_id: str, *, error_code: str, at: str) -> None:
    """Record the Plaid error that stopped a sync, so the connections panel can say what is
    wrong (and offer a reconnect when that is the fix). Cleared by the next successful sync.
    A no-op if the Item was disconnected in the meantime."""
    try:
        _table.update_item(
            Key={"pk": _pk(sub), "sk": plaid_item_sk(item_id)},
            UpdateExpression="SET errorCode = :code, errorAt = :at",
            ConditionExpression="attribute_exists(sk)",
            ExpressionAttributeValues={":code": error_code, ":at": at},
        )
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def delete_plaid_item(sub: str, item_id: str) -> bool:
    """Delete a disconnected Item's record. Its transactions are deliberately left alone —
    they are spending history, and removing them is a separate, owner-approved purge
    (ADR-014: every Plaid row is tagged with its source and Item for exactly that)."""
    response = _table.delete_item(
        Key={"pk": _pk(sub), "sk": plaid_item_sk(item_id)},
        ReturnValues="ALL_OLD",
    )
    return "Attributes" in response


def get_plaid_txn_date(sub: str, transaction_id: str) -> str | None:
    """The date of a stored Plaid transaction, via its pointer — or None if it isn't stored."""
    item = _table.get_item(
        Key={"pk": _pk(sub), "sk": plaid_txn_pointer_sk(transaction_id)}
    ).get("Item")
    return item["date"] if item else None


def _txn_put(sub: str, item_body: dict, *, only_if_new: bool) -> dict:
    put: dict = {
        "TableName": _TABLE_NAME,
        "Item": {
            "pk": _pk(sub),
            "sk": txn_sk(item_body["date"], item_body["txnId"]),
            **item_body,
        },
    }
    if only_if_new:
        put["ConditionExpression"] = "attribute_not_exists(sk)"
    return {"Put": put}


def _pointer_put(sub: str, transaction_id: str, date_str: str) -> dict:
    return {"Put": {
        "TableName": _TABLE_NAME,
        "Item": {
            "pk": _pk(sub),
            "sk": plaid_txn_pointer_sk(transaction_id),
            "type": "PLAIDTXN",
            "date": date_str,
        },
    }}


def _delete(sub: str, sk: str) -> dict:
    return {"Delete": {"TableName": _TABLE_NAME, "Key": {"pk": _pk(sub), "sk": sk}}}


# Why a transaction was cancelled matters: only a failed *condition* means "that row is
# already there". A conflict with another writer or a throttle means "nothing was written,
# try again" - reading those as "already exists" would silently skip a row.
_CONDITION_FAILED = "ConditionalCheckFailed"
_TRANSIENT_REASONS = frozenset({
    "TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded",
})
_TRANSACT_ATTEMPTS = 4


def _cancellation_codes(err: ClientError) -> list[str] | None:
    """Per-item reason codes of a cancelled transaction (``"None"`` for an item that was
    fine), or None when ``err`` is not a cancellation at all."""
    if err.response.get("Error", {}).get("Code") != "TransactionCanceledException":
        return None
    reasons = err.response.get("CancellationReasons") or []
    return [str((reason or {}).get("Code") or "None") for reason in reasons]


def _transact(items: list[dict]) -> bool:
    """Run a write transaction whose **first** item may carry an only-if-new condition.

    True when it committed. False only when the transaction was cancelled *solely* because
    that first item's condition failed, i.e. the row is already stored. A conflict or throttle
    is retried a few times and then raised, as is anything else: the sync then fails with its
    cursor unmoved, and a re-run finishes the job.
    """
    for attempt in range(1, _TRANSACT_ATTEMPTS + 1):
        try:
            _client.transact_write_items(TransactItems=items)
            return True
        except ClientError as err:
            codes = _cancellation_codes(err)
            if codes is None:
                raise
            failed = [code for code in codes if code != "None"]
            if failed == [_CONDITION_FAILED] and codes[0] == _CONDITION_FAILED:
                return False
            transient = bool(failed) and all(code in _TRANSIENT_REASONS for code in failed)
            if not transient or attempt == _TRANSACT_ATTEMPTS:
                raise
            time.sleep(0.05 * 2 ** attempt)
    return False  # unreachable; keeps the return type total


def _with_decision(sub: str, item_body: dict, previous: dict) -> dict:
    """``item_body`` carrying ``previous``'s categorization, with index keys rebuilt for the
    new row's own date and ID (the GSI sort keys embed both)."""
    item = {k: v for k, v in item_body.items() if k not in _GSI_FIELDS}
    for field in _DECISION_FIELDS:
        if field in previous:
            item[field] = previous[field]
    if item.get("categoryId"):
        item.update(gsi1_keys(sub, item["categoryId"], item["date"], item["txnId"]))
    if item.get("needsReview"):
        item.update(gsi2_keys(sub, item["date"], item["txnId"]))
    return item


def insert_plaid_transaction(sub: str, item_body: dict) -> bool:
    """Add a Plaid transaction and its pointer. False if the transaction already exists —
    dedupe is key-equality on Plaid's ``transaction_id`` (AP 7)."""
    return _transact([
        _txn_put(sub, item_body, only_if_new=True),
        _pointer_put(sub, item_body["txnId"], item_body["date"]),
    ])


def update_plaid_transaction(
    sub: str, item_body: dict, *, stored_date: str
) -> tuple[str, str | None]:
    """Apply Plaid's current version of a transaction that is already stored.

    Returns ``(outcome, categoryStatus)`` where outcome is ``"missing"`` (pointer without a
    row — the caller inserts), ``"unchanged"`` (nothing the bank reported differs — no write)
    or ``"updated"``.

    Only the source fields are rewritten; the categorization is never touched. When the date
    changed, the row has to move (the date is in its sort key): the old row is deleted and the
    new one written, carrying the categorization, in one transaction.
    """
    txn_id = item_body["txnId"]
    stored = _table.get_item(Key={"pk": _pk(sub), "sk": txn_sk(stored_date, txn_id)}).get("Item")
    if stored is None:
        return "missing", None
    status = stored.get("categoryStatus")

    if stored_date != item_body["date"]:
        _transact([
            _delete(sub, txn_sk(stored_date, txn_id)),
            _txn_put(sub, _with_decision(sub, item_body, stored), only_if_new=False),
            _pointer_put(sub, txn_id, item_body["date"]),
        ])
        return "updated", status

    changed = {f: item_body[f] for f in SOURCE_FIELDS
               if f in item_body and stored.get(f) != item_body[f]}
    # accountType is sticky: once a row is known to be a loan row it stays one, even after
    # the account drops out of /accounts/get (a closed loan) and the stored account list
    # forgets it — otherwise its payment would start counting as income again.
    dropped = [f for f in SOURCE_FIELDS
               if f not in item_body and f in stored and f not in STICKY_SOURCE_FIELDS]
    if not changed and not dropped:
        return "unchanged", status

    names: dict[str, str] = {}
    values: dict[str, object] = {}
    expr = ""
    if changed:
        parts = []
        for i, (field, value) in enumerate(changed.items()):
            names[f"#s{i}"] = field
            values[f":s{i}"] = value
            parts.append(f"#s{i} = :s{i}")
        expr += "SET " + ", ".join(parts)
    if dropped:
        for i, field in enumerate(dropped):
            names[f"#r{i}"] = field
        expr += " REMOVE " + ", ".join(f"#r{i}" for i in range(len(dropped)))
    kwargs: dict = {
        "Key": {"pk": _pk(sub), "sk": txn_sk(stored_date, txn_id)},
        "UpdateExpression": expr.strip(),
        "ConditionExpression": "attribute_exists(sk)",
        "ExpressionAttributeNames": names,
    }
    if values:
        kwargs["ExpressionAttributeValues"] = values
    _table.update_item(**kwargs)
    return "updated", status


def merge_pending_transaction(
    sub: str, item_body: dict, *, pending_transaction_id: str
) -> tuple[str, str | None]:
    """A pending charge has posted: replace the pending row with the posted one.

    Plaid gives the posted transaction a new ID, so without this the owner would see the
    charge twice, or lose the category they had put on the pending row. In one transaction the
    posted row is written carrying the pending row's categorization, and the pending row and
    its pointer are deleted. Nothing is re-categorized.

    Returns ``(outcome, categoryStatus)``: ``"no_pending"`` when the pending row is not stored
    (it was removed in an earlier sync, so the link is gone — the caller inserts the posted
    row as new), otherwise ``"merged"``.
    """
    pending_date = get_plaid_txn_date(sub, pending_transaction_id)
    pending = None
    if pending_date is not None:
        pending = _table.get_item(
            Key={"pk": _pk(sub), "sk": txn_sk(pending_date, pending_transaction_id)}
        ).get("Item")
    if pending is None:
        return "no_pending", None

    drop_pending = [
        _delete(sub, txn_sk(pending_date, pending_transaction_id)),
        _delete(sub, plaid_txn_pointer_sk(pending_transaction_id)),
    ]
    written = _transact([
        _txn_put(sub, _with_decision(sub, item_body, pending), only_if_new=True),
        _pointer_put(sub, item_body["txnId"], item_body["date"]),
        *drop_pending,
    ])
    if not written:
        # Only reached when the posted row is *confirmed* already stored (its only-if-new
        # condition failed). It keeps its own categorization, and the pending row still has
        # to go so the charge is not counted twice. A conflict or throttle never gets here:
        # `_transact` raises, so the pending row is never deleted without its posted row.
        _transact(drop_pending)
    return "merged", pending.get("categoryStatus")


def delete_plaid_transaction(sub: str, transaction_id: str) -> bool:
    """Plaid says a transaction no longer exists: delete the row and its pointer together.

    False when it was not stored (already merged into its posted row, or never seen).
    Hard delete by design — point-in-time recovery is the undo (ADR-014).
    """
    stored_date = get_plaid_txn_date(sub, transaction_id)
    if stored_date is None:
        return False
    _transact([
        _delete(sub, txn_sk(stored_date, transaction_id)),
        _delete(sub, plaid_txn_pointer_sk(transaction_id)),
    ])
    return True
