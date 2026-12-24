---
name: wrap-slice
description: End-of-slice checklist — verify tests and deployment, bring all canonical docs current (CLAUDE.md phase marker is blocking), commit, push, open the PR, and hand off cleanly.
---

# Wrap up a slice

Run these steps in order. The docs step is blocking: a slice is not done until the next
session can cold-start from `CLAUDE.md` alone.

## 1. Verify the work

- Unit tests green: `python -m pytest backend/tests -q`.
- If the slice changed deployed behavior, confirm it was actually deployed and smoke-tested
  end-to-end (real infra, not just unit tests). If smoke testing didn't happen, say so
  plainly — do not mark the slice complete.

## 2. Security review — the pre-commit gate (blocking — financial data)

Ledgerly handles banking/transaction/financial data, so a security review is part of the
definition of done for **every** slice, not an occasional pass. This runs **before the
commit in step 5** — it is the local pre-commit gate.

- Run the **`/security-review`** skill over the slice's diff.
- **Triage every finding.** Either fix it, or record an explicit, reasoned decision to
  accept/defer it (and route that to a follow-up slice or the parking lot in the plan doc).
  **Never commit with an unexplained finding** — an unaddressed finding blocks the commit.
- Re-check the standing invariants this project must never regress: identity only from the
  verified JWT, never the request payload (FR-1.3); no secrets in code/repo/logs (NFR-4.3);
  least-privilege IAM, no `*` on resources (NFR-4.4); encryption at rest + in transit;
  nothing sensitive logged. Note in the PR body that the review ran and how findings were
  resolved.

> **Defense in depth:** `/security-review` is the *local pre-commit gate*. CodeQL (SAST)
> and Dependabot (dependency updates) are the *remote net* — they re-scan every PR and on a
> weekly schedule (`.github/workflows/codeql.yml`, `.github/dependabot.yml`). Green locally
> is expected to stay green on the PR; if the remote net flags something new, triage it the
> same way before merge.

## 3. Code review — advisory correctness pass (not a gate)

A second axis the security gate and CI don't cover: **logic correctness** and diff
cleanliness. Adopted after the Slice 3 trial, which found two real bugs (a 500-instead-of-400
crash and a seed-ordering bug that could strand the owner with no categories) that CI, the
tests, and `/security-review` all passed clean over — with zero false positives at `medium`.

- Run the **`/code-review medium`** skill over the slice's diff, after `/security-review`
  and before the commit in step 5.
- **This is advisory, not blocking.** Unlike `/security-review`, a finding here does not
  block the commit — triage each one and either fix it or note why it's deferred. Correctness
  findings need human judgment; a false positive must never be able to stop a good slice.
- `medium` is the default effort — fewer, higher-confidence findings. Reach for `high`/`max`
  only when a slice is unusually dense or risky (broader coverage, more uncertain findings).
- Note in the PR body that it ran and how findings were resolved.

## 4. Bring the docs current (blocking)

- **`docs/ledgerly-plan.md`** — the linchpin. Flip the slice to ✅ on the status
  board (add the PR link once it exists), fill in its **Completion notes** (what shipped,
  what was deployed/verified, gotchas discovered, wrinkles deferred), check off exit
  criteria, and sanity-check that the *next* slice's section still reflects reality. This is
  what makes the next session's cold start cheap.
- **`CLAUDE.md` "Current build phase"** — refresh the pointer: current slice, last completed
  slice. It stays compact; detail belongs in the plan doc.
- **`docs/ledgerly-adl.md`** — every decision the slice forced is captured as an ADR
  (they should already exist from /start-slice step 6; verify). Update the index table and
  the "Last updated" line.
- **`docs/ledgerly-architecture.md`** — if implementation contradicted the doc,
  correct the doc (don't silently code around it — the contradiction should be explained),
  bump the version, add a change-log row.
- **`docs/ledgerly-evaluation.md`** — add the slice's evaluation beat (lifecycle
  stage 6): did it meet its exit criteria, what did it actually cost, what worked, what
  surprised us, and where each finding is routed (a requirement, an ADR, a future slice, or
  the parking lot).
- **Memory** — save durable gotchas (account-level constraints, API behaviors that
  contradict docs) that future sessions need; update the memory index.

## 5. Commit and push

- Commits follow a conventional style (`feat(infra):`, `fix(...):`, `docs:`, `test:`), each
  ending with the Co-Authored-By trailer.
- Logical commits: infra / backend / tests / docs separated where it's natural.
- Push the slice branch to origin.

## 6. Open the PR

```bash
gh pr create --base main
```

PR body: what the slice delivers, exit criteria and how each was verified (including
smoke-test evidence), decisions/ADRs added, doc corrections made.

## 7. Explain the diff — advisory, not a gate

Run the `explain-diff` skill against the PR just opened:

```bash
gh pr diff <N>
```

It renders `docs/explainers/YYYY-MM-DD-<slug>.html` — background, intuition, code walkthrough,
and a five-question quiz. Commit it on the slice branch and push, so it arrives with the PR the
owner is about to review.

Ledgerly is an explicit learning vehicle, and most of the code here is agent-generated; this step
is how the owner's understanding keeps pace with what's actually deployed. Skip it only if the
slice is trivial or docs-only — and say so rather than silently omitting it.

## 8. Blind review, then merge (owner cadence, 2026-11-16)

After steps 4–7 have landed on the branch, the PR is in its **final state**. Then:

1. Run **`/harness:review-pr`** on it — a fresh, read-only subagent that has not seen this conversation.
2. **Verdict fail?** Fix the blockers, push, wait for CI, and run `/harness:review-pr` again on the
   new commit. **Verdict inconclusive?** Fix what stopped it (a check that did not run, an
   unconfirmed commit) and re-run the same way, or stop and ask the owner. Repeat until a round
   returns **pass** on the PR's final commit. "No blockers" alone is not enough.
3. **CI green on that same commit?** (`gh pr checks <N>` — every check passing.)
4. Only when both hold: `gh pr ready <N>` (if a draft), then **merge it yourself**
   (`gh pr merge <N> --squash --delete-branch`, matching how earlier slices merged).

**Do not merge — stop and ask the owner — if the PR deletes data, touches prod, changes a UI, or
needs an owner decision** (CLAUDE.md "Who merges"). For a UI change, first run the browser
function check and take the before/after screenshots as the dev Sandbox user, and report both in the
PR body as "Who merges" says. Merging deploys `dev` via `deploy.yml`; **prod
promotion stays the owner's manual approval** — never approve the `prod` environment gate.

## 9. Hand off

Tell the user, explicitly:

- PR URL, what's in it, and **that it was merged** (or why it was not).
- What each review found — `/security-review`, `/code-review`, every `/harness:review-pr` round —
  and how each blocker/should-fix was fixed or deferred (and where it was routed).
- The explainer path from step 7 (or why it was skipped).
- That `dev` deploys on merge and **prod waits for their approval** in GitHub.
- Any threads deliberately left open, so they land in the next session's plan rather than
  being forgotten.
