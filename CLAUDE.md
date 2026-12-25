# Ledgerly: project context for Claude Code

> Loaded at the start of every session, so keep it short. Rules, traps and pointers go here.
> Status belongs in the plan, reasons in the ADL, design in the architecture doc.

Ledgerly is a personal budgeting app for its owner (single user). Bank transactions arrive by
Plaid sync or CSV upload, an LLM files each one into an owner-defined category, and a dashboard
shows budget vs. actual per category for each budget cycle (a calendar month, or two weeks aligned
to payday). It is also the owner's learning vehicle for LLM pipelines, AWS serverless, IaC/CI-CD
and full-stack work. Most code here is agent-written, so explain choices that aren't obvious.

## Canonical docs (trust these first)

Work runs as a cycle: requirements, architecture, implementation, testing, deployment, evaluation
(`KICKOFF.md`). Each doc in `docs/` owns one question:

| File | Owns |
|---|---|
| `ledgerly-plan.md` | **When:** slice order, scope, exit criteria, status board, completion notes |
| `ledgerly-architecture.md` | **How/where:** design, data model, routes, sequences. Consult it first; it wins on design |
| `ledgerly-adl.md` | **Why:** the ADRs |
| `ledgerly-requirements.md` | **What:** the FR-/NFR- numbers cited everywhere |
| `ledgerly-backlog.md` | Inbox for things noticed mid-slice (`[B-n]`), triaged into a slice, the parking lot or an ADR. Not a second roadmap |
| `ledgerly-evaluation.md` | Metrics and retrospectives that seed the next cycle |
| `ledgerly-glossary.md` | Terms, services, cross-cloud parallels |

- `PLAID_PLAN.md` holds the Plaid test steps and maintenance rules: read them before changing
  Plaid code. Its status notes and purge runbook stop at Slice 9; the plan has the current status.
- Frozen, leave untouched: `KICKOFF.md`, `docs/ledgerly-reference.md` (original scoping notes) and
  `docs/ledgerly-build-notes.md` (per-file notes and slice history moved out of this file).
- **ADR before code.** If a decision isn't covered by the architecture doc, write it into the ADL
  before the code that implements it.

## Layout

- `backend/core/`: pure domain logic, **no AWS imports** (the portability seam and unit-test
  surface). `backend/adapters/`: boto3 and outbound HTTP. `backend/functions/`: thin handlers.
- `backend/ops/` (owner-run maintenance, dry run by default) and `backend/eval/` (accuracy harness)
  are not Lambdas. Lambdas ship with **no third-party runtime dependencies**: there is no pip step.
- `infra/`: CDK in Python. `Ledgerly-dev` and `Ledgerly-prod` share one account; `Ledgerly-cicd`
  (the GitHub OIDC deploy role) was deployed once by hand.
- `frontend/`: React + Vite + TypeScript SPA. The dashboard has a real stylesheet
  (`dashboardStyles.ts`); the other panels keep inline styles until [B-3].

## Commands

```bash
# from the repo root; the first two use the backend venv, the last the infra venv
ruff check backend infra
(cd backend && python3 -m pytest)                      # moto-backed, no AWS needed
(cd frontend && npm ci && npm run build && npm test)   # build includes the typecheck
(cd infra && cdk synth --all && python3 check_plaid_environments.py && python3 -m pytest -q tests)
```

CI runs all of these on every PR. Local venvs drift below their manifests ([B-9]), so re-run
`pip install -r` on `backend/requirements-dev.txt` and `infra/requirements.txt` before trusting a
green local result. The infra venv also needs pytest, which `checks.yml` installs separately.

`npm run dev` serves `http://localhost:5173`, but the SPA's `/config.json` exists only in the
deployed bucket, so it has no backend unless you point it at the dev stack's config.

## AWS account and profile

Ledgerly has its own AWS account (ADR-010): **`816020558700`**, region **`us-east-1`**, profile
**`ledgerly-dev`**. The same SSO login reaches a different project (CareerVault, `768396678224`).

- **Always prefix AWS/CDK/SAM commands with `AWS_PROFILE=ledgerly-dev` (or pass
  `--profile ledgerly-dev`). Never rely on a default profile.** The SessionStart hook,
  `/start-slice` and the account pin in `infra/app.py` all check this; stop on a mismatch.
- **Never remove the `AWS_PROFILE` pin from `.mcp.json`.** The owner's user-level `aws-mcp` entry
  has no pin, and a stale `agent-toolkit` profile points at CareerVault.
- **Infrastructure is CDK, always** (NFR-5.1). Anything that changes infrastructure goes through
  `infra/` and the pipeline. The `aws-mcp` server (preferred) and the AWS CLI are for reads and
  diagnosis only; the MCP server can create resources, and must not.
- **Check for a relevant AWS skill before AWS work** and prefer its guidance to general knowledge.
  Skills don't know this account's Bedrock limits (see Traps).
- **Verify, don't guess**, on API parameters, IAM permissions, limits and error codes. Say when you
  are unsure.
- **Secrets:** the only runtime secrets are Plaid's two per stage in Secrets Manager (ADR-014).
  **Never fetch a secret value into context:** no `GetSecretValue`, no printing `.env`. Describing
  a secret (name, existence, last-changed date) is fine. A new secret needs an ADR first.
- Use hyphens, not em dashes, in AWS resource names and descriptions.

## Deploying

- Merging to `main` deploys `dev`, then `prod` waits for the owner's approval of the GitHub `prod`
  environment. Pushes that touch only docs, `*.md`, `.claude/`, `.gitignore` or `.mcp.json` don't
  deploy. `main` is not branch-protected.
- **Review `cdk diff` before every deploy** (ADR-004).
- **`dev` from a branch:** build the SPA first (without `frontend/dist` only `config.json` ships),
  show the `cdk diff` in chat, then run this from `infra/`. An exact-match allow rule on the
  owner's machine permits it, and [B-10] will replace it with a GitHub Action.
  `npx --yes aws-cdk@2.1148.1 deploy Ledgerly-dev --profile ledgerly-dev --require-approval never`
- **Deployed ≠ working:** the pipeline deploys code, it does not exercise it. A slice whose exit
  criteria include live behaviour is **not done until someone runs those criteria against the
  deployed stack**; a green `deploy.yml` is not evidence. Slice 5 sat "deployed" and broken for 12
  days.

## Conventions

_Binding._

- **Identity** comes from the verified token's claims, never the request (FR-1.3). Data is scoped
  by the `USER#<sub>` partition (ADR-006).
- **Secrets** never in code, repo or logs (NFR-4.3). This repo is public.
- **Diagram as code:** re-render with `docs/render_architecture.py` in the same commit as any
  change to the system's shape.
- **Slices:** `/start-slice` and `/wrap-slice` run each one. Read the plan's status board and the
  current slice's section at session start, and update the plan when a slice wraps.
- **Security gate:** `/security-review` is a blocking pre-commit step every slice. CodeQL and
  Dependabot are the remote net.
- **Code review:** `/code-review medium` runs at `/wrap-slice` as an **advisory** correctness pass.
  Triage its findings; a false positive never blocks a slice.
- **Explain the diff:** `explain-diff` runs at `/wrap-slice` (advisory) and writes
  `docs/explainers/YYYY-MM-DD-<slug>.html`, committed with the slice. An explainer records one
  change and is never authoritative.
- **Who merges (owner decision, 2026-11-16; pass required since 2026-11-20; supersedes the
  2026-08-02 split):** Claude merges **any** PR — slice or cleanup — only when **both** hold on the
  PR's *final* commit (after the doc updates): (1) a blind **`/harness:review-pr`** returns the
  verdict **pass** for that exact commit, and (2) **CI is green** on that same commit.
  - A **fail** or **inconclusive** verdict never merges without the owner. "No blockers" is not
    enough: inconclusive means a check did not run, the commit could not be confirmed or the diff
    was not fully read. Claude may fix the cause, push, let CI re-run and re-run
    `/harness:review-pr` on the new commit; only a pass on the final commit, with CI green, lets
    Claude merge. Otherwise stop and ask the owner.
  - Afterwards, tell the owner what the reviews found and what was merged.
  - **Still waits for the owner, regardless of review/CI:** anything that **deletes data**,
    anything that **touches prod** (including approving the `prod` environment gate in
    `deploy.yml` — merging deploys `dev` only; prod promotion stays the owner's approval), and
    anything that needs an **owner decision** (product behaviour, cost, scope, an ADR choice).
    When it isn't obvious which side a PR falls on, ask.
  - **UI changes wait for the owner too** (owner, 2026-12-13; proposed in agent-harness #12 as
    ADR-0006): a PR that changes pages, components, styles, client routes or the client code behind
    a control merges only once its body reports the browser function check and before/after
    screenshots that the reviewer's UI check asks for, and the owner says it's good. This repo is
    public: take screenshots as the dev Sandbox user, never commit them or attach them to the PR,
    and say in the body where the owner can see them.
  - `Bash(gh pr merge:*)` is allowlisted in `.claude/settings.local.json` for this.
- **Blind review after every PR (owner rule, 2026-11-15; binding):** after opening *any* PR —
  slice or cleanup — run **`/harness:review-pr`** (and again on the final state before merging). It reviews the PR in a fresh, read-only subagent
  (`harness:pr-reviewer` from the shared harness plugin, applying `.claude/review-checklist.md`
  as it stands on the base branch) that has not seen the building conversation, and reports
  blocker / should-fix / nit findings with file:line plus a pass / fail / inconclusive verdict
  bound to the commit it judged. **Fix every
  blocker** (push, let CI re-run, and re-run `/harness:review-pr` on the new commit, since a verdict
  covers only the commit it judged), then
  **tell the owner what it found** — blockers and how each was fixed, should-fixes and what was
  done or deferred — when reporting the merge (see "Who merges"). It complements `/code-review` and `/security-review`; it doesn't replace them.

## Browser checks (Playwright MCP)

- Use the `playwright` MCP server to see UI work: layout, console and network errors, real flows.
  It complements vitest and doesn't replace it; CI runs no browser. A fresh machine needs
  `npx playwright install chromium`.
- The `@playwright/mcp` pin is deliberate (`0.0.x` has no semver protection); bump it on purpose.
- The committed config is headless; the owner's machine runs headed through an uncommitted local
  edit to `.mcp.json`. The owner signs in, and **Claude never types passwords**. Sign-in
  also needs an authenticator code (MFA is required).
- The browser profile persists, so real Cognito tokens sit on disk. Don't point it at prod casually.

## Traps

- **Cycles** are addressed in the API by `current` or an ISO date inside the cycle, **never the raw
  ID** (`M#2026-07`, `B#2026-07-10`): a mis-encoded `#` would silently address a cycle that doesn't
  exist. Windows derive from the cadence history, so a cadence change never rewrites past cycles.
- **`includeCategorized` is a `force` flag in the SQS message**, not a filter where rows are
  enqueued. The categorizer skips anything not `uncategorized` (that keeps redelivery free), so a
  filter at enqueue would be undone silently.
- **Clearing a budget deletes the item.** "No target" is the item's absence, not a zero.
- **Bedrock:** the categorizer runs Claude Sonnet 4.6. This account can invoke Haiku 4.5, Sonnet
  4.5 and Sonnet 4.6, and is denied Opus 4.7, Opus 4.8 and Sonnet 5. The availability API reports
  the denied models as available, so **only an invocation proves access** (ADR-008 amendment).
  Model IDs are inference profiles (`us.…`).
- **The 0.8 confidence threshold is inclusive and unvalidated** ([B-8]): exactly 0.80 auto-files.
  Settle both when Slice 7 sizes the review queue.
- **Plaid environments:** `dev` is Sandbox and `prod` is Production on the free trial (ADR-016).
  `infra/check_plaid_environments.py` proves each stage reaches only its own host.
- **Sandbox data belongs to the dev Sandbox user, never the owner's partition** (ADR-015). Nothing
  enforces this ([B-11]). `backend/ops/purge_plaid_sandbox.py` cleans up: dry run
  first, and executing needs the fingerprint it prints.
- **`accountType` on a Plaid row is sticky:** updates set it and never remove it, because `loan`
  rows are left out of every dashboard figure by it.
- **Cognito logout** needs `client_id` and `logout_uri` (`auth.ts`), not the OIDC parameters.

## Cost

**$10/month hard ceiling** (NFR-1.1), Bedrock included. AWS Budgets alarms at $5 actual and $8
forecast. Raising the ceiling, or a paid Plaid plan, needs an ADR and the owner.

## Current build phase

_A pointer only. The plan's status board and completion notes hold the detail._

- **Slice 10** (Plaid Production) is live on prod. Open: linking the credit cards paid from
  checking, since card spending shows nowhere until then, and a look at the prod dashboard.
- **Slice 6** (budgets and dashboard) is merged, but its live exit criteria are still unchecked in
  the plan. Don't treat it as done until they are run.
- **Last completed:** Slice 9 (Plaid Sandbox ingest).
- **Next:** Slice 7 (review queue and corrections).
