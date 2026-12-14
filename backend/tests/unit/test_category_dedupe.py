"""Duplicate-category cleanup: the planner (pure) and the owner-run script (moto).

The planner decides what moves and what is deleted in the owner's real data, so the tests pin
what it must leave alone as hard as what it must change.
"""
from __future__ import annotations

import importlib
import json
import sys

import boto3
import pytest
from moto import mock_aws

from core.category_dedupe import DedupeBlockedError, orphans, plan_dedupe

SUB = "owner-sub"
PK = f"USER#{SUB}"


def _cat(cat_id, name, status="active", kind=None):
    item = {"sk": f"CAT#{cat_id}", "categoryId": cat_id, "name": name, "status": status}
    if kind:
        item["kind"] = kind
    return item


def _txn(txn_id, cat_id, date="2026-12-01"):
    return {"sk": f"TXN#{date}#{txn_id}", "txnId": txn_id, "date": date, "categoryId": cat_id,
            "gsi1pk": f"{PK}#CAT#{cat_id}", "gsi1sk": f"TXN#{date}#{txn_id}"}


def _budget(cycle, cat_id, cents):
    return {"sk": f"BUDGET#{cycle}#{cat_id}", "type": "budget", "cycleId": cycle,
            "categoryId": cat_id, "amountCents": cents}


PARTITION = [
    {"sk": "PROFILE"},
    _cat("A-HOUSING", "Housing"),
    _cat("B-HOUSING", "Housing"),
    _cat("A-GROC", "Groceries"),
    _cat("transfers", "Transfers", kind="transfer"),
    _txn("t1", "B-HOUSING"),
    _txn("t2", "B-HOUSING"),
    _txn("t3", "A-HOUSING"),
    _txn("t4", "A-GROC"),
    {"sk": "TXN#2026-12-02#t5", "txnId": "t5", "date": "2026-12-02", "categoryId": None},
    _budget("M#2026-12", "A-HOUSING", 150000),
    _budget("M#2026-11", "A-HOUSING", 150000),
    _budget("M#2026-11", "B-HOUSING", 150000),
    {"sk": "RULE#rent co", "categoryId": "A-HOUSING"},
]


def test_keeps_the_copy_with_more_transactions_and_moves_the_other():
    plan = plan_dedupe(PARTITION)
    assert plan.merges == {"A-HOUSING": "B-HOUSING"}
    assert plan.transactions == ["TXN#2026-12-01#t3"]
    assert plan.rules == ["RULE#rent co"]
    assert plan.budget_moves == [("BUDGET#M#2026-12#A-HOUSING", "BUDGET#M#2026-12#B-HOUSING")]
    assert plan.budget_drops == ["BUDGET#M#2026-11#A-HOUSING"]  # same amount already kept
    assert plan.categories == ["CAT#A-HOUSING"]
    assert plan.summary()["names"] == {"Housing": 1}


def test_never_touches_unique_categories_transfers_or_uncategorized_rows():
    plan = plan_dedupe(PARTITION)
    touched = set(plan.categories) | set(plan.transactions) | set(plan.rules)
    assert "CAT#A-GROC" not in touched and "CAT#transfers" not in touched
    assert "TXN#2026-12-01#t4" not in touched and "TXN#2026-12-02#t5" not in touched


def test_names_match_without_case_or_extra_spaces_and_active_beats_archived():
    plan = plan_dedupe([_cat("Z1", "Dining  out"), _cat("A1", "dining out", status="archived"),
                        _txn("t1", "A1"), _txn("t2", "A1")])
    assert plan.merges == {"A1": "Z1"}  # archived loses even with more transactions


def test_ties_keep_the_lowest_id_so_a_rerun_picks_the_same_copy():
    assert plan_dedupe([_cat("B", "Health"), _cat("A", "Health")]).merges == {"B": "A"}


def test_different_budgets_for_the_same_cycle_block_the_plan():
    items = [_cat("A", "Housing"), _cat("B", "Housing"),
             _budget("M#2026-12", "A", 150000), _budget("M#2026-12", "B", 140000)]
    with pytest.raises(DedupeBlockedError, match="Housing in M#2026-12"):
        plan_dedupe(items)


def test_three_copies_with_the_same_budget_keep_one_budget():
    items = [_cat("A", "Housing"), _cat("B", "Housing"), _cat("C", "Housing"),
             _budget("M#2026-12", "B", 150000), _budget("M#2026-12", "C", 150000)]
    plan = plan_dedupe(items)
    assert plan.merges == {"B": "A", "C": "A"}
    assert plan.budget_moves == [("BUDGET#M#2026-12#B", "BUDGET#M#2026-12#A")]
    assert plan.budget_drops == ["BUDGET#M#2026-12#C"]


def test_three_copies_with_different_budgets_block():
    items = [_cat("A", "Housing"), _cat("B", "Housing"), _cat("C", "Housing"),
             _budget("M#2026-12", "B", 150000), _budget("M#2026-12", "C", 1)]
    with pytest.raises(DedupeBlockedError, match="Housing in M#2026-12"):
        plan_dedupe(items)


def test_orphans_are_rows_pointing_at_a_missing_category():
    items = [_cat("A", "Housing"), _txn("t1", "A"), _txn("t2", "GONE"),
             {"sk": "TXN#2026-12-03#t3", "categoryId": None}, _budget("M#2026-12", "GONE", 1)]
    assert orphans(items) == ["BUDGET#M#2026-12#GONE", "TXN#2026-12-01#t2"]


def test_no_duplicates_means_an_empty_plan():
    plan = plan_dedupe([_cat("A", "Housing"), _cat("B", "Groceries"), _txn("t", "A")])
    assert not plan.merges and not plan.transactions


def test_the_fingerprint_changes_when_the_plan_does():
    before = plan_dedupe(PARTITION).digest
    after = plan_dedupe([*PARTITION, _txn("t9", "A-HOUSING")]).digest
    assert before != after


@pytest.fixture
def script(monkeypatch):
    for var, value in (("AWS_DEFAULT_REGION", "us-east-1"), ("AWS_ACCESS_KEY_ID", "testing"),
                       ("AWS_SECRET_ACCESS_KEY", "testing"), ("AWS_SESSION_TOKEN", "testing")):
        monkeypatch.setenv(var, value)
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="ledgerly-dev",
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"},
                       {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"},
                                  {"AttributeName": "sk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST")
        table = boto3.resource("dynamodb").Table("ledgerly-dev")
        for item in PARTITION:
            table.put_item(Item={"pk": PK, **item})
        sys.modules.pop("ops.dedupe_categories", None)
        module = importlib.import_module("ops.dedupe_categories")
        monkeypatch.setattr(module, "LEDGERLY_ACCOUNT",
                            boto3.client("sts").get_caller_identity()["Account"])
        yield module, table


def _rows(table):
    return {i["sk"]: i for i in table.query(
        KeyConditionExpression=boto3.dynamodb.conditions.Key("pk").eq(PK))["Items"]}


def test_listing_and_dry_run_change_nothing(script, capsys):
    module, table = script
    before = _rows(table)
    assert module.main([]) == 0
    assert json.loads(capsys.readouterr().out.split("\n\n")[0]) == {PK: {"housing": 2}}
    assert module.main(["--sub", SUB]) == 0
    assert "--selection " + plan_dedupe(list(before.values())).digest in capsys.readouterr().out
    assert _rows(table) == before


def test_dry_run_says_which_copy_stays(script, capsys):
    module, _ = script
    assert module.main(["--sub", SUB]) == 0
    assert ("Housing: keep B-HOUSING (active, 2 transactions); merge in A-HOUSING "
            "(active, 1 transactions)") in capsys.readouterr().out


def test_wrong_account_is_refused(script, monkeypatch):
    module, table = script
    before = _rows(table)
    monkeypatch.setattr(module, "LEDGERLY_ACCOUNT", "816020558700")
    assert module.main(["--sub", SUB]) == 2
    assert _rows(table) == before


def test_conflicting_budgets_block_the_script(script, capsys):
    module, table = script
    table.put_item(Item={"pk": PK, **_budget("M#2026-12", "B-HOUSING", 1)})
    assert module.main(["--sub", SUB]) == 3
    assert "BLOCKED" in capsys.readouterr().out


def test_execute_needs_the_printed_fingerprint(script):
    module, table = script
    before = _rows(table)
    assert module.main(["--sub", SUB, "--execute", "--selection", "000000000000"]) == 2
    assert _rows(table) == before


def test_execute_merges_and_leaves_everything_pointing_at_the_kept_copy(script, tmp_path):
    module, table = script
    digest = plan_dedupe(list(_rows(table).values())).digest
    assert module.main(["--sub", SUB, "--execute", "--selection", digest,
                        "--manifest-dir", str(tmp_path), "--settle-seconds", "0"]) == 0
    rows = _rows(table)
    assert "CAT#A-HOUSING" not in rows and rows["CAT#B-HOUSING"]["status"] == "active"
    assert rows["TXN#2026-12-01#t3"]["categoryId"] == "B-HOUSING"
    assert rows["TXN#2026-12-01#t3"]["gsi1pk"] == f"{PK}#CAT#B-HOUSING"
    assert rows["RULE#rent co"]["categoryId"] == "B-HOUSING"
    assert rows["BUDGET#M#2026-12#B-HOUSING"]["amountCents"] == 150000
    assert not [sk for sk in rows if sk.startswith("BUDGET#") and sk.endswith("#A-HOUSING")]
    assert rows["TXN#2026-12-01#t4"]["categoryId"] == "A-GROC"  # untouched
    assert len(list(tmp_path.iterdir())) == 1  # the manifest
    assert not plan_dedupe(list(rows.values())).merges


def test_a_row_changed_mid_run_keeps_the_duplicate_instead_of_stranding_it(script, tmp_path):
    module, table = script
    items = list(_rows(table).values())
    plan = plan_dedupe(items)
    # The owner re-files t3 after the plan was read but before its move.
    table.update_item(Key={"pk": PK, "sk": "TXN#2026-12-01#t3"},
                      UpdateExpression="SET categoryId = :g",
                      ExpressionAttributeValues={":g": "A-GROC"})
    assert module._execute(table, SUB, items, plan, settle_seconds=0) == ["TXN#2026-12-01#t3"]
    rows = _rows(table)
    assert rows["CAT#A-HOUSING"]["status"] == "archived"  # kept, not deleted
    assert rows["TXN#2026-12-01#t3"]["categoryId"] == "A-GROC"  # owner's edit stands


def test_a_row_filed_into_the_duplicate_after_its_move_keeps_the_duplicate(script, tmp_path):
    module, table = script
    items = list(_rows(table).values())
    plan = plan_dedupe(items)
    real_read = module._read_partition

    def read_after_a_late_categorizer_write(t, sub):
        # A categorizer run already in flight files a new row into the archived copy.
        t.put_item(Item={"pk": PK, **_txn("late", "A-HOUSING", "2026-12-09")})
        return real_read(t, sub)

    module._read_partition = read_after_a_late_categorizer_write
    try:
        assert module._execute(table, SUB, items, plan, settle_seconds=0) == []
    finally:
        module._read_partition = real_read
    rows = _rows(table)
    assert rows["CAT#A-HOUSING"]["status"] == "archived"  # kept: something still uses it
    again = plan_dedupe(list(rows.values()))
    assert again.merges == {"A-HOUSING": "B-HOUSING"}
    assert again.transactions == ["TXN#2026-12-09#late"]  # a re-run picks it up


def test_a_budget_changed_mid_run_is_not_deleted(script):
    module, table = script
    items = list(_rows(table).values())
    plan = plan_dedupe(items)
    table.update_item(Key={"pk": PK, "sk": "BUDGET#M#2026-11#A-HOUSING"},
                      UpdateExpression="SET amountCents = :a",
                      ExpressionAttributeValues={":a": 99})
    assert module._execute(table, SUB, items, plan, settle_seconds=0) == ["BUDGET#M#2026-11#A-HOUSING"]
    rows = _rows(table)
    assert rows["BUDGET#M#2026-11#A-HOUSING"]["amountCents"] == 99
    assert rows["CAT#A-HOUSING"]["status"] == "archived"


def test_the_wait_comes_after_the_archive_and_before_any_move(script, monkeypatch):
    module, table = script
    items = list(_rows(table).values())
    seen = {}

    def fake_sleep(seconds):
        rows = _rows(table)
        seen.update(seconds=seconds, status=rows["CAT#A-HOUSING"]["status"],
                    t3=rows["TXN#2026-12-01#t3"]["categoryId"])

    monkeypatch.setattr(module.time, "sleep", fake_sleep)
    module._execute(table, SUB, items, plan_dedupe(items))
    assert seen == {"seconds": module.SETTLE_SECONDS, "status": "archived", "t3": "A-HOUSING"}
    assert module.SETTLE_SECONDS > 300  # the categorizer Lambda's timeout


def test_a_budget_set_on_the_kept_copy_mid_run_is_not_overwritten(script):
    module, table = script
    items = list(_rows(table).values())
    plan = plan_dedupe(items)
    # During the wait the owner sets December's budget on the kept copy.
    table.put_item(Item={"pk": PK, **_budget("M#2026-12", "B-HOUSING", 7)})
    assert module._execute(table, SUB, items, plan, settle_seconds=0) == [
        "BUDGET#M#2026-12#B-HOUSING"]
    rows = _rows(table)
    assert rows["BUDGET#M#2026-12#B-HOUSING"]["amountCents"] == 7  # the owner's
    assert rows["BUDGET#M#2026-12#A-HOUSING"]["amountCents"] == 150000  # left in place
    assert rows["CAT#A-HOUSING"]["status"] == "archived"


def test_a_copy_restored_mid_run_is_not_deleted(script, monkeypatch):
    module, table = script
    items = list(_rows(table).values())
    plan = plan_dedupe(items)
    real_read = module._read_partition

    def read_then_owner_restores(t, sub):
        rows = real_read(t, sub)
        t.update_item(Key={"pk": PK, "sk": "CAT#A-HOUSING"}, UpdateExpression="SET #s = :a",
                      ExpressionAttributeNames={"#s": "status"},
                      ExpressionAttributeValues={":a": "active"})
        return rows

    monkeypatch.setattr(module, "_read_partition", read_then_owner_restores)
    assert module._execute(table, SUB, items, plan, settle_seconds=0) == ["CAT#A-HOUSING"]
    assert _rows(table)["CAT#A-HOUSING"]["status"] == "active"


def test_rules_move_before_the_wait(script, monkeypatch):
    module, table = script
    items = list(_rows(table).values())
    seen = {}
    monkeypatch.setattr(module.time, "sleep", lambda s: seen.update(
        rule=_rows(table)["RULE#rent co"]["categoryId"]))
    module._execute(table, SUB, items, plan_dedupe(items))
    assert seen == {"rule": "B-HOUSING"}
