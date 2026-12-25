# Ledgerly build notes (frozen)

Per-file component notes and slice-by-slice phase notes that used to load into every Claude Code
session from `CLAUDE.md`. Moved here word for word on 2026-12-25 to keep that file short.

**A snapshot, not a source of truth.** Nothing here is updated, some of it was already out of date
when it moved, and none of it is a rule. For what holds now, read `CLAUDE.md` (rules and traps),
`ledgerly-plan.md` (status and completion notes), `ledgerly-architecture.md` (design), the ADL
(reasons) and the code. "Below" and "above" refer to the old file, which is
`git show ce6dcb4:CLAUDE.md`.

---

## Components / functions

_Seeded in Slice 1 (walking skeleton); grows per slice._

- **`backend/core/`** — pure domain logic, **no AWS imports** (portability seam + unit-test
  surface). `settings.py`: default monthly PROFILE + projection. `cycles.py`: budget-cycle
  engine (FR-4.2) — cycle IDs/windows derived from the cadence history, clamped so no cycle
  straddles a cadence change; `plan_cadence_change` = change-effective-next-cycle.
  `categories.py`: category shape/validation + starter set (FR-4.4). `ids.py`: stdlib ULID
  (no runtime deps — the Lambda asset has no `pip` step). `csv_normalize.py`: format-keyed
  CSV parser registry (FR-2.3; Chase-checking impl) → normalized txns + counted row errors,
  never raises on a bad row (FR-2.5); natural key `sha256(account·date·amountCents·rawDesc·
  balanceCents)[:16]` (ADR-012). `accounts.py`: account label→id (ADR-013). `imports.py`:
  import record + statuses. `transactions.py`: txn item shape + `auto` status + GSI1/GSI2 key
  helpers (categorizer writes these). `categorize/`: **Categorizer interface** (swappable model
  seam, ADR-008) + §3.2 decision matrix (`decide_llm`: threshold → auto vs kept-guess-with-review;
  null/invalid id → uncategorized, nothing mis-filed) + prompt/forced-tool contract.
  `merchant_rules.py`: `RULE#<merchant>` read seam (FR-3.4; read-only until Slice 7).
  `budgets.py` (Slice 6): budget item shape/validation + **the whole dashboard aggregation**
  (`summarize` — per-category rows + totals, AWS-free so the arithmetic the owner trusts is
  unit-testable; spend = negated net so refunds net down, synthetic Uncategorized row, `remaining`
  counts only budgeted categories). `cycles.py` also gained `previous_cycle`/`recent_cycles`
  (the FR-5.3 picker, AP 15).
- **`backend/adapters/`** — AWS-facing persistence (boto3). `dynamo.py`:
  `get_or_create_settings` (AP #1), `update_cadence` (FR-4.2), `list/create/update_category`
  (AP #2/#3), Slice-4: `create/get/list_imports` + `set_import_status` (AP 11),
  `claim_file` (AP 12, file idempotency — recognizes its own replay), `put_transaction`
  (AP 7, row idempotency), `query_transactions` (AP 6), plus Slice-5: `list_category_choices`,
  `get_rule` (AP 13), `get_transaction`, `apply_categorization` (AP 10, correction-preserving
  update + GSI1/GSI2 maintenance), plus Slice-6: `list_budgets` (AP 4), `put_budget`/
  `delete_budget` (AP 5 — clearing *deletes*, since "no target" is the item's absence),
  `first_transaction_date` (AP 15's lower bound). `s3.py`: presigned PUT URL + `<sub>/<importId>` key
  round-trip. `bedrock.py`: `BedrockCategorizer` via **boto3 `invoke_model`** (not the
  `anthropic` SDK — zero runtime deps), inference-profile `us.anthropic.claude-sonnet-4-6`
  (INFERENCE_PROFILE-only; Opus 4.8 was the original choice but this account cannot invoke it —
  ADR-008 amendment 2026-08-03), forced-tool structured output. `sqs.py`: best-effort
  categorization enqueue (a failed enqueue never fails a persisted import, FR-3.5).
- **`backend/functions/`** — thin handlers, identity from verified JWT claims only (FR-1.3):
  `api_settings` (`GET`/`PATCH /settings`, live cycle), `api_categories` (`GET`/`POST
  /categories` + `PATCH /categories/{id}`), `api_imports` (`POST /imports` presign +
  `GET /imports[/{id}]` polling), `api_transactions` (`GET /transactions?from&to` +
  **`POST /transactions/recategorize`** — the [B-7] re-drive; uncategorized-only by default,
  `includeCategorized` → a `force` flag the *categorizer* honours, because its own replay-skip
  would otherwise ignore re-runs), `api_cycles` (`GET /cycles` picker,
  `GET /cycles/{cycleRef}/summary`, `PUT /cycles/{cycleRef}/budgets/{categoryId}` — **`cycleRef`
  is `current` or an ISO date *inside* the cycle, never the raw `M#…` ID**, whose `#` would have
  to survive URL encoding; the server derives the canonical ID), the
  **S3-triggered `importer`** (parse → file/row idempotent puts → import summary → enqueue added
  rows; no-op on redelivered terminal imports), and the **SQS-triggered `categorizer`**
  (rule-first → batched Bedrock → correction-preserving updates; partial-batch-failure → DLQ).
  `backend/ops/` (not a Lambda, excluded from the asset): owner-run maintenance — the Plaid
  Sandbox purge (ADR-015) and the duplicate-category merge ([B-14]); both dry-run by default.
  `backend/eval/` (not a Lambda): the label/score accuracy harness A/Bing Sonnet 4.6 vs Haiku 4.5.
- **`infra/` (CDK, Python)** — `LedgerlyStack` (per-stage `Ledgerly-dev`/`Ledgerly-prod`) =
  constructs: `Data` (DynamoDB single table + GSI1/GSI2, PITR), `Auth` (Cognito pool +
  Hosted-UI/PKCE client + owner user), `Ingest` (private SSE-S3 upload bucket: TLS-only,
  30-day object expiry, CORS scoped to the SPA origin[s]; import Lambda; S3→Lambda
  notification on `.csv`), `Api` (HTTP API + JWT authorizer + settings/categories/imports/
  transactions/**cycles** Lambdas via a shared `_api_lambda` helper, each table-scoped
  least-privilege; imports Lambda also gets `s3:PutObject` on the bucket; importer **and the
  transactions Lambda** get `sqs:SendMessage` on the categorization queue), `Categorization` (SQS queue + DLQ maxReceive 3 + DLQ-depth
  alarm + categorizer Lambda + Bedrock `InvokeModel` IAM scoped to the one model's profile +
  foundation-model ARNs, ADR-008/009), `Web` (private S3 + CloudFront + runtime `config.json`),
  `Ops` (AWS Budgets billing alarm). Separately, `LedgerlyCicdStack` (`Ledgerly-cicd`,
  account-global, deployed once) =
  `Cicd` construct: GitHub OIDC provider + narrow `ledgerly-github-deploy` role (ADR-011).
- **`.github/` (CI/CD)** — `checks.yml` (reusable test/lint/synth gate) called by `ci.yml`
  (PRs) and `deploy.yml` (push to `main` → deploy `dev`, then manual-approved `prod` via the
  `cdk-deploy` composite action); `codeql.yml` (SAST); `dependabot.yml`.
- **`frontend/` (React+Vite+TS)** — Hosted-UI PKCE login, fetches runtime `/config.json`.
  `api.ts` = typed client (bearer token on every call) + `accountLabelFromFilename`/
  `formatCents` helpers. `SettingsPanel` = cadence + current cycle; `CategoriesPanel` =
  category CRUD; **`DashboardPanel`** (Slice 6, leads the app) = budget vs. actual per category
  for a cycle + totals band + cycle picker + inline budget editing, styled via
  `dashboardStyles.ts` — a **real stylesheet**, not inline styles, because the layout needs media
  queries (FR-5.4) and `:hover`/`:focus`; the other panels keep inline styles until [B-3];
  **`BankConnectionsPanel`** (Slice 9; hides itself on a 404) = Plaid Link connect (+ the
  `/oauth/plaid` bank-sign-in return, `plaidOAuth.ts`),
  Sync now, Reconnect (update mode, one keyed `usePlaidLink` per token), Disconnect;
  `ImportPanel` = CSV upload (presign → PUT to S3 → poll import report) +
  recent imports; `TransactionsPanel` = date-window transaction table with a **Category** column that reflects
  the async pipeline (reads Uncategorized until the categorizer runs, then the category name +
  a "review" tag on low confidence, Slice 5); `styles.ts` = shared inline styles.

---

## Build phase notes, as of 2026-12-24

**Slice 10 — Plaid Production on prod (free trial, ADR-016/017 Accepted 2026-12-01): 🔨 LIVE on prod (2026-12-02).**
#67 merged and deployed; the owner linked their checking on prod. Open: linking the credit cards
paid from checking (the checking-side card payment files as a transfer, so card spending shows
nowhere until the card itself is linked) and a look at the prod dashboard. Prod sign-in needs a TOTP code (MFA required).

**Slice 9 — Plaid Sandbox ingest: ✅ COMPLETE (2026-11-16)** — #61 (backend) + #62 (Bank
connections UI). Verified live on `dev` through the real UI (Playwright) as the **dev-only Cognito
Sandbox user** (`…+sandbox@gmail.com`, `PlaidSandboxUser`); Plaid build-kit acceptance PASS
(`PLAID_PLAN.md`). **Next:** Slice 7 (review queue + the **Transfer category** — the gap the
`user_good` persona exposed) — check the plan's status board.

Worth knowing before touching Plaid code:
- **ADR-015:** Plaid rows carry `accountType`; `loan` rows are left out of every dashboard figure
  (`core/plaid_items.excluded_from_spend`). `accountType` is a *sticky* source field — updates
  set it, never remove it. **Sandbox data belongs to the Sandbox user, never the owner's
  partition** (convention, not enforced — [B-11]); `backend/ops/purge_plaid_sandbox.py` cleans
  the owner's partition if it happens (dry run first; execution needs the printed fingerprint).
- Routes (owner-confirmed): `POST /plaid/link-token` (`{itemId}` → update mode), `/plaid/exchange`,
  `/plaid/sync`, `GET /plaid/items`, `DELETE /plaid/items/{itemId}` — both stages (ADR-016).
- **Deploying `dev` from a branch:** an exact-match allow rule lets Claude run `npx --yes
  aws-cdk@2.1148.1 deploy Ledgerly-dev --profile ledgerly-dev --require-approval never`; show the
  `cdk diff` in chat first. [B-10] replaces this with a dispatchable GitHub Action.
- **Playwright** runs headed on the owner's machine (`.mcp.json`, local change); the owner signs
  in, Claude never types passwords. Cognito logout needs `client_id` + `logout_uri` (`auth.ts`).

_The Slice 6 notes below predate Slice 9 and have not been re-verified here._

**Slice 6 — budgets & at-a-glance dashboard: 🔨 CODE-COMPLETE (2026-08-07), PR open, NOT yet
verified live. Slice 5 ✅ complete (2026-08-03).**

⛔ **Slice 6 is not done.** Its exit criteria are live ones and a green deploy is not evidence
(the Slice-5 lesson, below). Outstanding against the **deployed dev stack**:

1. **Run `POST /transactions/recategorize` over 2026-06-01 → 2026-07-31** (the "Recategorize this
   window" button on the Transactions panel) and confirm the **153 stranded transactions**
   actually categorize. Until that runs, [B-7] is built but the data is still stranded.
2. Answer "where is my money going, am I over anywhere?" from the deployed dashboard; set budget
   amounts for `M#2026-06`/`M#2026-07` (owner input — there are **no budgets in the table at all**).
3. Check the phone layout, and the past-cycle picker (June/July are where the real data is —
   **the current cycle is nearly empty**, so the picker is how you see anything).

**What landed:** [B-7] recategorize endpoint · budgets per category per cycle (AP 4/5) ·
`GET /cycles/{cycleRef}/summary` aggregation (AP 4+6) · `GET /cycles` picker (AP 15) · the
dashboard with a real design pass · [B-6] infra pins. 216 backend + 19 frontend tests; architecture
→ v1.6. No new ADR (design covered by §2.2/§2.4/§3.3; two §2.5 route-shape notes instead).

**Two things worth knowing before touching this code:**
- **`cycleRef` is `current` or an ISO date inside the cycle — never the raw `M#2026-07` ID.** The
  `#` would have to survive URL encoding, and a mis-encoded ID would silently address a
  nonexistent cycle whose budgets would persist unread. The server derives the canonical ID.
- **`includeCategorized` is a `force` flag *in the SQS message*, not a filter at the enqueue
  site.** The categorizer independently skips anything not `uncategorized` (that skip is what
  makes redelivery free), so filtering at enqueue would have been silently undone by the consumer.

**Dev data as of 2026-08-07:** 153 real uncategorized txns (one checking account: 59 June, 94 July) · 8
categorized synthetic (`slice5-smoke-checking`, Aug 1–2) · 15 categories · **0 budgets**. The
profile cadence was reverted to monthly-only (a stray biweekly entry from a Slice-3 smoke test was
removed by direct item edit; prior value `[{monthly, 2026-07-01}, {biweekly, anchor 2026-07-24,
from 2026-08-01}]`).

Slice 5 shipped 2026-07-21 (#25) and was **broken on arrival for 12 days**: every categorizer
invocation failed with `AccessDeniedException` on Opus 4.8. Root cause was **account-tier
eligibility, not a missing model agreement** — the owner accepted the agreement (CloudTrail-
confirmed) and invocation was *still* denied, as was Sonnet 5 as a control. Invocable on this
account: **Haiku 4.5 · Sonnet 4.5 · Sonnet 4.6**; denied: **Opus 4.7 · Opus 4.8 · Sonnet 5**.
Categorizer switched to **Claude Sonnet 4.6** (#41, ADR-008 amendment) — interim; revisit →
Sonnet 5 if the owner's frontier-tier request is granted. **Note for future Bedrock debugging:
all four `get-foundation-model-availability` fields read AVAILABLE/AUTHORIZED for a model that
cannot be called — only invocation is a reliable signal.**

**Verified live 2026-08-03:** redriving the DLQ (`sqs start-message-move-task`) returned the
original failed message; the categorizer wrote **8/8 in ~24s** (NFR-2.2 budget is ~2 min) at
**8/8 accuracy**, with calibrated confidence — 0.99 on unambiguous merchants, 0.85 Amazon, 0.80
Walgreens. ⚠ Walgreens scored *exactly* 0.80 and auto-filed, so the threshold is **inclusive
(`>=`)** — confirm that's intended when Slice 7 sizes the review queue. Earlier, the DLQ path was
verified by an unforced real failure (3 retries 360s apart → DLQ → alarm, everything left
Uncategorized): FR-3.5's "un-filed, never mis-filed" promise proven on real infrastructure.

**Still open from Slice 5:** the eval baseline stays deferred (**[B-8]**), so the **0.8 confidence
threshold remains unvalidated** beyond the 8-row smoke set — note that when Slice 7 sizes the
review queue, along with the ⚠ above (the comparison is inclusive, so 0.80 exactly auto-files).
[B-7]'s endpoint was built in Slice 6; running it live is what finally un-strands the 153 rows.

- Last completed: Slice 5 — `core/categorize/` (Categorizer interface + §3.2 decision
  matrix + prompt/forced-tool contract), `core/merchant_rules.py` (RULE# read seam),
  `adapters/bedrock.py` (BedrockCategorizer via **boto3 `invoke_model`**, not the `anthropic`
  SDK — zero runtime deps) + `adapters/sqs.py` (best-effort enqueue) + `dynamo.py`
  categorization methods (`list_category_choices`, `get_rule`, `apply_categorization` —
  correction-preserving + GSI1/GSI2 maintenance), `functions/categorizer` (SQS-triggered,
  rule-first → batched Bedrock, partial-batch-failure → DLQ), `CategorizationConstruct`
  (SQS+DLQ+alarm+Bedrock IAM), and `backend/eval/` (label/score harness, now A/Bing Sonnet 4.6
  vs Haiku 4.5). Confidence threshold **0.8** (owner-approved). **Bedrock note:** the models are
  INFERENCE_PROFILE-only → model id `us.anthropic.claude-sonnet-4-6`; IAM grant covers profile +
  foundation-model ARNs (ADR-008 impl notes). No new ADR (design covered by ADR-008/009 +
  architecture §3.2). No diagram re-render — the async pipeline was already depicted.
- Prior: Slice 4 — presigned CSV upload → S3 → import Lambda → transactions,
  FR-2.1–2.5. New `IngestConstruct` (upload bucket + S3-triggered importer);
  `core/csv_normalize.py` format-keyed parser (Chase checking); three-level idempotency
  (file hash / row natural key / S3 redelivery). Two ADRs from the owner's real
  exports: **ADR-012** (natural key includes `balanceCents` so legit same-day/-amount/
  -merchant charges aren't collapsed) + **ADR-013** (owner-confirmed account label at upload).
  Architecture → v1.4. 124 backend + 13 frontend tests; ruff clean. Everything lands
  **Uncategorized** (categorization is Slice 5). **New process:** `ledgerly-backlog.md` — a
  build-time observation inbox — introduced this slice (first entry B-1: the import Account
  field is free text with no registry → a first-class Accounts entity + dropdown picker,
  since `accountId` is a dedupe-key component). **Frontend stays intentionally basic** (inline
  styles) — visual pass deferred (backlog B-3).
- Last completed: Slice 3 — `core/cycles.py` budget-cycle engine (cycle IDs/windows from the
  cadence history, clamped so no cycle straddles a change; change-effective-next-cycle,
  FR-4.2); categories CRUD + starter set (FR-4.1/4.4); settings cadence UI. 69 backend + 5
  frontend tests. Deployed dev + prod via the pipeline on merge (PR #21); owner smoke-tested
  dev, unauth/bad-token → 401 verified. `/code-review` adopted into `/wrap-slice` as an
  advisory step. No new ADR (design covered by architecture §2.4/§2.6).
- Prior: Slice 2 — GitHub OIDC deploy pipeline (ADR-011). Push to `main` runs the
  reusable `checks.yml` gate → auto-deploys `dev` → `prod` promotes on manual approval
  (GitHub Environment `prod`, owner = required reviewer). Zero long-lived AWS keys: a narrow
  `ledgerly-github-deploy` role only assumes the CDK bootstrap roles. New stacks:
  `Ledgerly-cicd` (OIDC provider + role, deployed once by hand) and `Ledgerly-prod`
  (deletion + termination protection on).
- Earlier: Slice 1 — walking skeleton deployed dev end-to-end (Cognito Hosted-UI/PKCE login →
  HTTP API JWT authorizer → `GET /settings` Lambda → DynamoDB round-trip, verified live);
  billing alarm; CI/CodeQL/Dependabot + AWS account guard (ADR-010) landed ahead of roadmap.
- Architecture (unchanged design): approved v1.1 → doc bumped to v1.2 (Slice-1 layout
  correction: AWS persistence lives in `backend/adapters/`, keeping `core/` AWS-free).
  ADR-001…011 Accepted.
- **Operational note:** every push to `main` now triggers a deploy run; pure-docs pushes are
  skipped via `deploy.yml` `paths-ignore`. `main` is not a protected branch (owner's call);
  the `prod` environment gate is the required-reviewer approval, not branch protection.
- **The roadmap lives in `docs/ledgerly-plan.md`** — slice order, per-slice scope,
  exit criteria, open decisions, and completion notes. Read the status board + current
  slice section at session start; update it when a slice wraps.
- Session rituals: `/start-slice` and `/wrap-slice` (project skills in `.claude/skills/`).

Refer to the architecture doc as you implement. If a decision needs to be made that isn't
covered, capture it as a new ADR in `ledgerly-adl.md` before coding it in.
