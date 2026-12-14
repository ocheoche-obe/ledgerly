"""Which records a duplicate-category cleanup changes — pure, no AWS imports.

Before 2026-12-14 two first loads at once could each seed the full starter set, so the owner
saw every starter category twice (the cause and its fix are in ``adapters.dynamo.
_ensure_starter_categories``). This module plans the cleanup from a list of one partition's
items, so the selection is unit-tested and ``ops/dedupe_categories.py`` stays a thin loop.

What counts as a duplicate: two or more ``CAT#`` items with the same name, compared without
case or extra spaces. The system Transfers category is never touched. Per name, one copy is
kept: an active one before an archived one, then the one holding the most transactions, then
the lowest ID. Every other copy is a duplicate, and for each the plan:

1. archives it, so the categorizer stops filing new transactions into it while the run goes;
2. moves its transactions onto the kept copy (``categoryId`` and the GSI1 drill-down key);
3. moves its merchant rules onto the kept copy;
4. moves its budgets onto the kept copy, or drops a budget the kept copy already has with
   the same amount;
5. deletes it.

The kept copy's name, status and order are left as they are. A budget on both copies for the
same cycle with *different* amounts blocks the plan: which amount is right is the owner's
call, not a script's. Two copies with the *same* amount for a cycle are not a conflict: one
budget moves (or stays on the kept copy) and the other is dropped.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from core.transfers import KIND_TRANSFER

CAT = "CAT#"
TXN = "TXN#"
RULE = "RULE#"
BUDGET = "BUDGET#"


class DedupeBlockedError(Exception):
    """The partition holds something the cleanup must not decide on its own."""


def name_key(name: str) -> str:
    return " ".join(str(name).split()).casefold()


@dataclass
class DedupePlan:
    # duplicate categoryId -> kept categoryId
    merges: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)  # kept categoryId -> its name
    # For the dry run's eyes only (not in the fingerprint): per name, which copy stays.
    groups: list[dict] = field(default_factory=list)
    transactions: list[str] = field(default_factory=list)  # sort keys to re-point
    rules: list[str] = field(default_factory=list)  # sort keys to re-point
    budget_moves: list[tuple[str, str]] = field(default_factory=list)  # (old sk, new sk)
    budget_drops: list[str] = field(default_factory=list)  # same amount already on the keeper

    @property
    def categories(self) -> list[str]:
        """Sort keys of the duplicate categories, archived first and deleted last."""
        return [CAT + dup for dup in sorted(self.merges)]

    @property
    def digest(self) -> str:
        """Fingerprint of exactly what the plan changes. The dry run prints it and an execute
        must quote it back, so a change only runs on the plan the owner looked at."""
        lines = [f"merge {d}>{k}" for d, k in sorted(self.merges.items())]
        lines += [f"txn {s}" for s in sorted(self.transactions)]
        lines += [f"rule {s}" for s in sorted(self.rules)]
        lines += [f"budget {a}>{b}" for a, b in sorted(self.budget_moves)]
        lines += [f"drop {s}" for s in sorted(self.budget_drops)]
        return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:12]

    def summary(self) -> dict:
        per_name: dict[str, int] = Counter(self.names[k] for k in self.merges.values())
        return {
            "duplicateCategories": len(self.merges),
            "names": dict(sorted(per_name.items())),
            "transactionsMoved": len(self.transactions),
            "rulesMoved": len(self.rules),
            "budgetsMoved": len(self.budget_moves),
            "budgetsDropped": len(self.budget_drops),
        }


def _budget_cycle(sk: str, category_id: str) -> str | None:
    """``BUDGET#<cycleId>#<categoryId>`` -> ``<cycleId>`` (cycle IDs hold a ``#`` themselves)."""
    suffix = "#" + category_id
    if not sk.startswith(BUDGET) or not sk.endswith(suffix):
        return None
    return sk[len(BUDGET):-len(suffix)]


def _describe(cat: dict, txn_counts: Counter) -> str:
    return (f"{cat['categoryId']} ({cat.get('status', 'active')}, "
            f"{txn_counts[cat['categoryId']]} transactions)")


def orphans(items: list[dict]) -> list[str]:
    """Rows whose ``categoryId`` names a category that no longer exists. A cleanup must never
    leave one, since the dashboard counts it in the totals but shows it in no category row."""
    existing = {i["sk"][len(CAT):] for i in items if i["sk"].startswith(CAT)}
    return sorted(i["sk"] for i in items
                  if not i["sk"].startswith(CAT) and i.get("categoryId")
                  and i["categoryId"] not in existing)


def plan_dedupe(items: list[dict]) -> DedupePlan:
    categories = [i for i in items
                  if i["sk"].startswith(CAT) and i.get("kind", "spend") != KIND_TRANSFER]
    txn_counts = Counter(i.get("categoryId") for i in items if i["sk"].startswith(TXN))

    groups: dict[str, list[dict]] = defaultdict(list)
    for cat in categories:
        groups[name_key(cat.get("name", ""))].append(cat)

    plan = DedupePlan()
    for copies in groups.values():
        if len(copies) < 2:
            continue
        copies.sort(key=lambda c: (c.get("status", "active") != "active",
                                   -txn_counts[c["categoryId"]], c["categoryId"]))
        keeper = copies[0]["categoryId"]
        plan.names[keeper] = copies[0]["name"]
        plan.groups.append({
            "name": copies[0]["name"],
            "keep": _describe(copies[0], txn_counts),
            "remove": [_describe(c, txn_counts) for c in copies[1:]],
        })
        for dup in copies[1:]:
            plan.merges[dup["categoryId"]] = keeper

    if not plan.merges:
        return plan

    budgets = {i["sk"]: i for i in items if i["sk"].startswith(BUDGET)}
    moving: dict[str, int] = {}  # target key -> amount already planned onto it
    conflicts: list[str] = []
    for item in sorted(items, key=lambda i: i["sk"]):
        sk, cat_id = item["sk"], item.get("categoryId")
        if cat_id not in plan.merges:
            continue
        keeper = plan.merges[cat_id]
        if sk.startswith(TXN):
            plan.transactions.append(sk)
        elif sk.startswith(RULE):
            plan.rules.append(sk)
        elif sk.startswith(BUDGET):
            cycle = _budget_cycle(sk, cat_id)
            target = f"{BUDGET}{cycle}#{keeper}"
            amount = int(item["amountCents"])
            existing = (int(budgets[target]["amountCents"]) if target in budgets
                        else moving.get(target))
            if existing is None:
                plan.budget_moves.append((sk, target))
                moving[target] = amount
            elif existing == amount:
                plan.budget_drops.append(sk)
            else:
                conflicts.append(f"{plan.names[keeper]} in {cycle}")
    if conflicts:
        raise DedupeBlockedError(
            "two copies of a category have different budgets for "
            + ", ".join(sorted(set(conflicts)))
            + ". Clear one of them in the app, then run this again.")
    plan.transactions.sort()
    plan.rules.sort()
    plan.budget_moves.sort()
    plan.budget_drops.sort()
    return plan
