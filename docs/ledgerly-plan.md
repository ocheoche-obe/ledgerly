# Ledgerly — Implementation Plan & Roadmap

**Status:** Living document — the authoritative "what order, what's done, what's next"
**Version:** 1.8
**Created:** 2026-07-12

---

## How to use this document

- **You (the owner):** the [Status board](#status-board) answers "where are we?"; the
  current slice's detail section answers "what are we doing and what do I need to decide?".
  Items marked ⚠ are decisions that will be brought to you *before* they're hit.
- **Claude:** read this at `/start-slice` (status board + current slice detail); update it
  at `/wrap-slice` (flip status, fill completion notes, confirm the next slice still holds).
  A slice is not done until this doc says so.

### Division of authority (no dual sources of truth)

Each doc owns one of the six questions:

| Document | Question | Owns |
|---|---|---|
| `ledgerly-requirements.md` | **Who / What** | users & personas; functional/non-functional requirements |
| `ledgerly-architecture.md` | **How / Where** | system design, data model, contracts, deployment target |
| `ledgerly-adl.md` | **Why** | every significant decision, as ADRs |
| **This document** | **When** | slice sequence & order, scope, status, completion notes |
| `ledgerly-evaluation.md` | — | stage-6 metrics & retrospectives that feed the next cycle |
| `CLAUDE.md` | — | compact session-start context; its phase marker just *points here* |

If this doc contradicts the architecture doc on a design matter, the architecture doc wins
and this doc gets fixed (or the contradiction becomes an ADR).

### The delivery lifecycle (this doc drives it)

Work runs the six-stage cycle from `KICKOFF.md`: **Requirements → Architecture →
Implementation → Testing → Deployment → Evaluation → (loop)**. Stages 3–5 (implementation,
testing, deployment) happen *inside each vertical slice* — a slice isn't done until it's
built, tested, and deployed. Stage 6 (evaluation) happens as a short beat at `/wrap-slice`
and as a fuller retrospective per release, both recorded in `ledgerly-evaluation.md`,
whose findings loop back into new requirements, ADRs, or slices here.

### Status legend

✅ done · 🔨 in progress · ⬜ not started · ⚠ has open decisions

---

## Guiding principles

1. **Vertical slices.** Every slice lands deployed and verified end-to-end (real
   infra, not just unit tests). "Works on localhost" is not an exit criterion unless the
   slice is frontend-only.
2. **ADR before code.** A decision the architecture doc doesn't cover gets written into
   the ADL *before* the code that implements it.
3. **Docs current before done.** `/wrap-slice` blocks on this doc, the ADL, and (when
   reality contradicted it) the architecture doc being updated.
4. **Cost ceiling.** $10/month (NFR-1.1). Slices that add a new paid service start with a
   budget-posture check. The billing alarm ships in Slice 1, before anything else.
5. **Learning vehicle.** When live cloud behavior contradicts the docs, surface the
   contradiction and correct the doc with reasoning — never silently code around it.
6. **Close the loop.** Every slice ends with a short evaluation beat; every release ends with
   a retrospective in `ledgerly-evaluation.md`. Findings route to a requirement, an
   ADR, a slice, or the parking lot — never nowhere.
7. **Diagram as code.** Architecture diagrams are generated from
   `docs/render_architecture.py` — any slice that changes the system shape re-renders the
   diagram in the same commit.

---

## Status board

| Slice | Name | Reqs covered | Status | PR |
|---|---|---|---|---|
| P0 | Requirements | — | ✅ approved v1.0 (2026-07-13) | — |
| P1 | Architecture design + foundational ADRs | — | ✅ complete (architecture v1.1 + slice roadmap approved 2026-07-13) | — |
| 1 | Walking skeleton (auth → API → data → UI, deployed) | FR-1, NFR-1.2, NFR-4.x | ✅ deployed to dev (2026-07-14) | [#1](https://github.com/ocheoche-obe/ledgerly/pull/1) |
| 2 | CI/CD **deploy** pipeline + prod promotion (test/lint/SAST CI already landed in Slice 1) | NFR-5.1/5.2/5.3 | ✅ deployed (2026-07-15) | [#19](https://github.com/ocheoche-obe/ledgerly/pull/19) |
| 3 | Categories, settings & budget-cycle engine | FR-4.1/4.2/4.4 | ✅ deployed (2026-07-19) | [#21](https://github.com/ocheoche-obe/ledgerly/pull/21) |
| 4 | CSV import end-to-end | FR-2.1–2.5 | ✅ deployed (2026-07-21) | [#23](https://github.com/ocheoche-obe/ledgerly/pull/23) |
| 5 | AI categorization pipeline + eval harness | FR-3.1–3.3, 3.5 | ✅ complete (2026-08-03) — deployed 2026-07-21, broken on arrival (Opus 4.8 not invocable on this account), model → Sonnet 4.6, verified live 8/8 in ~24s. Eval baseline deferred ([B-8]) | [#25](https://github.com/ocheoche-obe/ledgerly/pull/25), [#41](https://github.com/ocheoche-obe/ledgerly/pull/41) |
| 6 | Budgets & at-a-glance dashboard | FR-4.3/4.5, FR-5.1–5.4 | 🔨 merged; its live exit criteria are still unchecked. Started 2026-08-07 — **includes [B-7]** (recategorize endpoint) as its first task, owner-approved 2026-08-03 | [#44](https://github.com/ocheoche-obe/ledgerly/pull/44) |
| 7 | Review queue, corrections & transaction management | FR-3.4, FR-6.1–6.3 | ⬜ | — |
| 8 | v1 hardening + first real cycle | NFR-7.x, success criteria | ⬜ | — |
| 9 | **Plaid Sandbox ingest** — runs next, *before* Slice 7 (owner reorder, 2026-11-14) | FR-2.3, NFR-4.3/4.5 | ✅ complete (2026-11-16) — verified live on dev through the real UI; Plaid acceptance PASS; ADR-014 + ADR-015 | [#61](https://github.com/ocheoche-obe/ledgerly/pull/61), [#62](https://github.com/ocheoche-obe/ledgerly/pull/62) |
| 10 | **Plaid Production on prod** (free trial, ADR-016/017 Accepted) + Transfer category | FR-2.3, NFR-1.1, NFR-4.x | 🔨 live on prod 2026-12-02 — merged and deployed; the owner linked their checking. Open: linking the credit cards paid from checking, and a look at the prod dashboard once the first sync has categorized | [#67](https://github.com/ocheoche-obe/ledgerly/pull/67) |

> Slicing rationale: Slice 1 is the **thinnest end-to-end proof** that the whole stack
> works deployed (the kit's rule) — thinner than the interview candidate ("CSV upload →
> visible in UI"), which is real functionality layered on infra that has to exist anyway.
> That candidate lands as Slice 4, and by then it rides on a proven skeleton and pipeline.

---

## Completed slices

### Phase 0 — Requirements ✅
Completed 2026-07-13. Opening interview run 2026-07-12 (all six questions answered; see
requirements §8 for resolved questions); `ledgerly-requirements.md` drafted, owner-reviewed,
and approved as **v1.0** with two amendments: two-week budget-cycle cadence option added
alongside the monthly default (FR-4.2), and investment/savings *contributions* confirmed
budgetable while investment tracking stays out of scope (§3). ADR-001 (AWS,
serverless-first) recorded during setup.

### Phase 1 — Architecture design ✅
Completed 2026-07-13. Architecture approved (owner review; one amendment — rendered
AWS-style diagram added as diagrams-as-code, `docs/render_architecture.py`). Outputs:
`ledgerly-architecture.md` v1.1 (WHERE §0.1, system design, access-pattern-first data
model with cycle-keyed budgets, sequence diagrams, cross-cutting concerns, CDK/IaC
structure), ADR-002…009 all Accepted (architecture committed at `a01f58a`), and the
slice roadmap below (slices 1–8, owner-approved 2026-07-13). Next: Slice 1 via
`/start-slice` in a fresh session.

---

## Implementation slices

> Slices are sized for one or two evening/weekend sessions (business constraint §6).
> Key refs for every slice: architecture doc §2 (data model), §3 (sequences), §5 (IaC).

### Slice 1 — Walking skeleton ✅ (deployed to dev 2026-07-14)

- **Goal:** prove the entire stack works end-to-end, deployed: the owner logs into the
  deployed SPA, it makes an authenticated API call, and data comes back from DynamoDB.
- **Scope in:** CDK app + `dev` stack (constructs: Auth, Data, Api, Web, Ops); Cognito
  user pool + one admin-created user; HTTP API + JWT authorizer; one API Lambda
  (`GET /settings` — creates/returns the PROFILE item, defaulting to monthly cadence);
  DynamoDB table + GSIs (full key schema from day one — it's cheap and avoids migration);
  minimal React SPA (login via hosted UI/PKCE, call `/settings`, render the result);
  S3+CloudFront hosting; **billing alarm ($5 actual / $8 forecast)**; repo layout per
  architecture §5.2.
- **Scope out:** CI/CD (Slice 2 — manual `cdk deploy` is acceptable *only* this slice);
  any real feature UI; custom domain.
- **⚠ Open decisions:** none — all covered by ADR-001…009 (+ ADR-010, account topology,
  recorded during setup).
- **Exit criteria:** ☑ owner logs in on the deployed dev URL and sees the settings
  round-trip (verified live in browser) ☑ unauthenticated API request → 401 (curl: no-token
  and bad-token both 401) ☑ billing alarm confirmed active (`ledgerly-dev-monthly`, $10,
  $5/$8 notifications) ☑ `pytest` runs (4 passing) ☑ docs current (CLAUDE.md conventions +
  components seeded).
- **Completion notes:**
  - **Deployed dev stack `Ledgerly-dev`** (account `816020558700`, us-east-1): DynamoDB
    single table + GSI1/GSI2 (PITR on); Cognito pool + Hosted-UI domain + PKCE client +
    seeded owner user; HTTP API + JWT authorizer + `GET /settings` Lambda (least-privilege,
    table-scoped); private S3 + CloudFront (OAC) serving the SPA + runtime `config.json`;
    AWS Budgets alarm. Site: the stack's CloudFront URL output.
  - **Layout decision:** kept `backend/core/` AWS-free (the doc's stronger principle) by
    putting the DynamoDB adapter in `backend/adapters/` rather than `core/repo/`.
    Architecture §5.2 corrected + bumped to v1.2 (no design change).
  - **ADR-010** added (dedicated AWS account per project) + the account guard
    (`.claude/check-aws-profile.sh`, SessionStart hook, `/start-slice` hard assertion,
    `app.py` account pin).
  - **Beyond roadmap (owner-requested):** CI (pytest/ruff/build/`cdk synth`), CodeQL SAST,
    Dependabot under `.github/`; ruff introduced as the Python linter. `/wrap-slice` now
    enforces `/security-review` as a blocking pre-commit gate.
  - **Security review:** fixed CORS + Cognito callback localhost leaking into prod, and
    pinned `aws-cdk@2` in CI. Deferred to Slice 8: SPA token storage (localStorage → XSS),
    CloudFront security headers/CSP, required MFA. Accepted: `grant_read_write_data` breadth
    (architecture §4.2 idiom, resource-scoped).
  - **Gotchas:** local Node is v26 (jsii-untested by CDK) → use
    `JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION=1` locally; CI uses Node 22. SPA sends the
    Cognito **access token** — confirmed accepted by the HTTP API JWT authorizer.
  - **Deferred to Slice 2:** the deploy pipeline itself (OIDC → auto-deploy dev, prod
    promotion) and prod stack creation. The prod-hardening CORS/callback fixes take effect
    when prod first deploys.

### Slice 2 — CI/CD pipeline + test scaffolding ✅ (deployed 2026-07-15)

- **Goal:** no more workstation deploys — merge to `main` ships `dev` automatically;
  `prod` exists and promotes on manual approval (NFR-5.2).
- **Already landed in Slice 1 (owner-requested):** the *CI-check* half — `ci.yml`
  (backend `pytest`/`ruff`, frontend build/test, `cdk synth`), CodeQL SAST, Dependabot.
  Slice 2 is now the *deploy* half only.
- **Scope in:** GitHub Actions with OIDC federation into a deploy role (no long-lived AWS
  keys); extend the pipeline: on merge to `main`, `cdk diff` → deploy `dev`; manually-
  approved `prod` promotion job; `prod` stack created (deletion + termination protection
  on); test scaffolding to grow: moto-based adapter tests for `backend/adapters`, first
  `vitest` tests for frontend — at minimum a smoke test (render `App`, assert the login
  screen appears) so the frontend CI job stops passing on `--passWithNoTests`. This gap
  became real 2026-07-15: the Dependabot wave landed React 19 + TS 7 + Vite 8 + vitest 4
  on `main` verified only by typecheck/build, with zero runtime coverage. The first
  pipeline deploy of this slice doubles as the runtime verification of that toolchain
  (browser login round-trip against dev).
- **Scope out:** e2e browser tests (revisit when the dashboard exists).
- **⚠ Open decisions:** none. (ADR-011 recorded the deploy-role model at slice start.)
- **Exit criteria:** ☑ push to `main` deploys dev with tests gating (run 29471170254:
  `checks` → `deploy-dev` success → `Ledgerly-dev` `UPDATE_COMPLETE`) ☑ prod promotion job
  runs and deploys the skeleton (manual approval → `Ledgerly-prod` `CREATE_COMPLETE`,
  termination protection on, API 401s unauth) ☑ no AWS secrets stored in GitHub (OIDC only)
  ☑ docs current.
- **Completion notes:**
  - **ADR-011 — OIDC deploy federation.** New stage-less `Ledgerly-cicd` stack (deployed
    once by hand, like `cdk bootstrap`) holds a GitHub OIDC provider + a **narrow** deploy
    role (`ledgerly-github-deploy`): its only power is `sts:AssumeRole`/`sts:TagSession` on
    the `cdk-hnb659fds-*` bootstrap roles — broad rights stay in the CFN exec role, zero
    long-lived AWS keys in GitHub. Trust scoped to exactly two subjects
    (`ref:refs/heads/main`, `environment:prod`).
  - **Pipeline shape.** `deploy.yml` on push to `main`: reusable `checks.yml` gate →
    `deploy-dev` (auto) → `deploy-prod` (GitHub Environment `prod`, required reviewer =
    owner). Build+deploy factored into a composite action (`.github/actions/cdk-deploy`)
    shared by both stages; the SPA is built (`npm ci && npm run build`) before `cdk deploy`
    because the `WebConstruct` reads `frontend/dist` as a plain-directory asset.
  - **CI refactor.** The Slice-1 `ci.yml` jobs became reusable `checks.yml`
    (`workflow_call`); `ci.yml` now runs it on PRs, `deploy.yml` runs it before deploying —
    one source of truth for the test gate.
  - **Test scaffolding (closed the wave gap).** moto-based adapter tests for
    `backend/adapters/dynamo.py` (3) + a vitest `App` smoke test (login screen renders);
    dropped `--passWithNoTests`. This is the runtime coverage the React 19 / TS 7 / Vite 8 /
    vitest 4 Dependabot wave lacked.
  - **`prod` stack now exists** (`CREATE_COMPLETE`, deletion + termination protection on):
    site and API addresses are in the stack's outputs. First prod deploy seeded the
    owner Cognito user (temp password emailed) — real prod login is a Slice 8 concern.
  - **Gotchas:** (1) moto adapter test hit `NoRegionError` in CI (no ambient AWS region;
    the Lambda runtime always sets `AWS_REGION`) → fixture pins region + dummy creds.
    (2) Now that the pipeline is live, **every push to `main` triggers a deploy run**; a
    `paths-ignore` (docs/`*.md`) was added to `deploy.yml` so pure-docs pushes don't spin up
    a deploy + a dangling prod-pending approval.
  - **Deferred:** e2e browser tests (revisit at the dashboard, Slice 6); adding branch
    protection to `main` (the prod environment's branch policy was relaxed to `null` because
    `main` is unprotected — owner's call whether to protect it) → parking lot / owner
    decision.

### Slice 3 — Categories, settings & budget-cycle engine ✅

- **Goal:** the owner can manage categories and set the budget-cycle cadence; the cycle
  math that everything downstream keys on exists and is thoroughly unit-tested.
- **Scope in:** `core/cycles.py` — cycle-ID computation (`M#…`/`B#…`), window resolution,
  cadence-change-effective-next-cycle semantics (FR-4.2), with exhaustive unit tests
  (month boundaries, anchor math, cadence transitions); categories CRUD API + UI
  (create/rename/archive — archive stubs reassignment until Slice 7 wires transactions);
  starter category set on first run (FR-4.4); settings UI (cadence + anchor date).
- **Scope out:** budget amounts (Slice 6); transaction reassignment on archive (Slice 7
  completes FR-4.5).
- **⚠ Open decisions:** starter category list contents — proposed default brought to
  owner during the slice (low stakes, fully editable).
- **Exit criteria:** ☑ cycle engine unit tests cover both cadences + transitions (20 tests:
  month boundaries, biweekly anchor/phase-lock, monthly↔biweekly transitions) ☑ docs current
  ☑ categories + settings manageable in deployed app (owner smoke-test: login → starter set
  present → created a category → cadence monthly→two-week) ☑ deployed via pipeline.
- **Completion notes:** _Deployed to `dev` **and** `prod` via the pipeline on merge of #21
  (run 29675341086 — `deploy-dev` + `deploy-prod` both success), keeping "no workstation
  deploys" intact (Option A; a workstation `cdk deploy` was also blocked by the auto-mode
  classifier, which aligned with the convention). Owner smoke-tested `dev` in-browser; unauth
  + bad-token requests to `/categories` and `PATCH /settings` verified → 401. `cdk diff`
  reviewed pre-PR (new `CategoriesFn` + 4 routes + CORS POST/PATCH; all table-scoped
  least-privilege)._
  - **Cycle engine (`core/cycles.py`)** — the heart of the slice, pure/AWS-free. Cycle IDs
    (`M#…`/`B#…`) + windows derived from the settings `cadences[]` history; windows are
    **clamped** to each cadence's span so no cycle straddles a cadence change (the transition
    cycle is just shorter, natural ID preserved). `plan_cadence_change` sets `effectiveFrom`
    at a future boundary so a change never rewrites the current/past cycles (FR-4.2). The
    **earliest cadence extends backward indefinitely** so back-dated CSV imports (Slice 4)
    still map to a cycle — this was a real bug the tests caught (clamp produced start>end).
  - **Categories (`core/categories.py` + adapter)** — CRUD (create/rename/archive), starter
    set seeded once on first `GET /categories`. Archive only flips status this slice;
    reassignment (FR-4.5) is Slice 7.
  - **Implementation calls (no ADR needed — covered by architecture §2.4/§2.6):**
    (1) **Hand-rolled ULID** (`core/ids.py`, stdlib-only) rather than a package — the Lambda
    asset ships as a plain source tree with no `pip install` step, so adding a dep would need
    a layer/vendoring; keeps the zero-runtime-deps posture. (2) **One method-routed Lambda
    per resource** (`SettingsFn` handles GET+PATCH; `CategoriesFn` handles GET/POST/PATCH).
    (3) `GET /settings` now also returns the **live current cycle** (engine-derived) so the
    SPA needs no date math and the engine is exercised in the deployed app.
  - **Code review adopted into cadence.** Ran `/code-review medium` as a trial this slice; it
    found 2 real correctness bugs (non-object `cadence` → 500 not 400; starter-seed flag set
    before the batch write → a crash could strand the owner with no categories) + 2 minor
    (stale-token = the known Slice-8 item; settings panel pre-filling a *scheduled* cadence).
    Fixed 1/2/4; #3 deferred to Slice 8. Zero false positives at `medium`. Now an **advisory
    (non-blocking) step 3 in `/wrap-slice`**.
  - **Tests:** 69 backend (cycle engine 20, categories/ids 15, adapter + handler integration
    via moto) + 5 frontend (api client + smoke). ruff clean; `/security-review` no findings.

### Slice 4 — CSV import end-to-end ✅

- **Goal:** the interview's slice-1 candidate, on real rails: upload a bank CSV, see
  transactions land in the deployed app with an import report.
- **Scope in:** presigned-upload flow (`POST /imports` → S3 PUT); import Lambda: parse,
  normalize (date/amount/direction/merchant), file- and row-level idempotency
  (FILEHASH#/txnId conditional puts), raw record preserved (FR-2.4), import summary with
  added/duplicate/failed counts (FR-2.5); import status UI (poll `GET /imports/{id}`,
  NFR-2.2); basic transaction list view (date-range query); source abstraction seam per
  FR-2.3 (parser behind an interface keyed by bank format).
- **Scope out:** categorization (Slice 5 — everything lands `Uncategorized` this slice);
  filters/search (Slice 7).
- **⚠ Open decisions (resolved at slice start):** the owner provided **two overlapping
  checking exports** (the second a month-to-date subset).
  Only one bank/format is in play, so one parser this slice. Two data-model decisions
  surfaced from the real exports and became ADRs before code: **ADR-012** (transaction
  natural key includes `balanceCents` — the real exports contain legitimately-distinct
  same-day/-amount/-merchant charges, e.g. three identical purchases on one day, that the
  §2.4 key would have silently collapsed; balance is stable per posted txn so FR-2.2
  holds) and **ADR-013** (account identity is an owner-confirmed `accountLabel` at upload,
  pre-filled from the filename).
- **Exit criteria:** ☑ re-uploading the same file adds zero duplicates (FR-2.2 — file-hash
  short-circuit; proven by `test_importer.py`, to be re-verified live) ☑ overlapping
  exports dedupe (row-level natural-key conditional put; integration-tested with two
  overlapping fixtures) ☑ malformed rows counted, not fatal (FR-2.5) ☑ import report
  visible (poll `GET /imports/{id}`) ☑ docs current ☑ deployed via pipeline + owner
  smoke-test (PR #23 merged; owner verified live on the deployed SPA — re-upload of the same
  file added 0 / 94 dup, the overlapping month-to-date file added only the fresh rows
  (+94 / 0 dup), FR-2.2 confirmed end-to-end).
- **Completion notes:** _Deployed via the pipeline on merge of #23 (Option A, no workstation
  deploy, as Slice 3). Owner smoke-tested the deployed app: same-file re-upload → 0 added,
  overlapping export → only new rows added, duplicates marked. 124 backend tests (was 69) +
  13 frontend (was 5); ruff clean; `cdk synth` green for dev + prod; `/security-review` no
  findings; `/code-review medium` advisory applied (dead-code drop + widened default txn
  window; pagination/cross-cycle browsing → backlog B-2)._
  - **CSV pipeline (pure core → adapters → Lambdas).** `core/csv_normalize.py` = a
    format-keyed parser registry (FR-2.3; one impl, Chase checking) that turns raw text
    into normalized txns + counted row errors and **never raises on a bad row** (FR-2.5);
    `core/accounts.py` (ADR-013 identity), `core/imports.py` (import record + statuses),
    `core/transactions.py` (txn item shape, all Uncategorized this slice). Adapters:
    `dynamo.py` grew file-hash/txn conditional puts + import R/W; new `s3.py` mints the
    presigned PUT + recovers `<sub>/<importId>` from the S3 event key (identity from the
    key, never client input). Lambdas: S3-triggered `importer`, `api_imports`
    (presign + polling), `api_transactions` (date-window list).
  - **Idempotency at three levels held end-to-end** (integration-tested): file
    (`FILEHASH#`), row (natural key incl. balance), and **S3 at-least-once redelivery** — a
    redelivered event for an already-terminal import is a no-op (guard added so counts don't
    recompute to all-duplicate); `claim_file` recognizes its own prior claim so a mid-crash
    replay resumes rather than false-flagging the file as a duplicate.
  - **New `IngestConstruct`** (upload bucket: private, SSE-S3, TLS-only, 30-day object
    expiry since raw is preserved in DynamoDB per FR-2.4, CORS scoped to the SPA origin[s]
    for the browser PUT; import Lambda: 2-min timeout, table + bucket-read least-privilege;
    S3→Lambda notification on `.csv`). `ApiConstruct` gained the imports/transactions
    Lambdas (+ `s3:PutObject` on the bucket so presigned URLs work) and their routes.
    **No SQS yet** (Slice 5). The architecture **diagram already depicted this exact ingest
    flow** (S3 CSV uploads → import_handler → DynamoDB, 30-day expiry), so no system-shape
    change to re-render.
  - **Frontend:** `ImportPanel` (file pick → account label pre-filled from filename &
    editable → presign → PUT to S3 → poll the report; recent-imports list) +
    `TransactionsPanel` (date-window table, signed amounts). `api.ts` typed client +
    `accountLabelFromFilename`/`formatCents` helpers (unit-tested).
  - **Docs:** ADR-012/013 added (index + bodies); architecture bumped to **v1.4** (§2.4 key
    formula + `IMPORT#.accountLabel`).
  - **Smoke-test observation → backlog:** the owner noted the import **Account** field is
    free text with no account registry, and (because `accountId` is a dedupe-key component,
    ADR-012) mistyping it — dropping the account number — would silently split history /
    break dedupe. Logged as **backlog B-1** (first-class Accounts entity + dropdown picker;
    the fix ADR-013 already anticipated). This observation also motivated creating
    `ledgerly-backlog.md` (build-time inbox in front of the parking lot).

### Slice 5 — AI categorization pipeline + eval harness ✅

- **Goal:** imported transactions get categorized automatically with confidence, async,
  and accuracy is *measured*, not vibes (NFR-5.3).
- **Scope in:** SQS queue + DLQ + alarm (ADR-009); categorizer Lambda: merchant-rule
  lookup → Bedrock (Claude Opus 4.8) with structured output, batched (architecture
  §3.2); confidence threshold → `needsReview` flag + GSI2; failure path → Uncategorized,
  never lost (FR-3.5); Bedrock IAM grant scoped to the one model; **eval harness**: a
  labeled sample set of the owner's real (anonymized-enough) transactions + a script that
  reports accuracy per run — the gate for prompt/model changes and the measurement for
  success criterion 2. **Baseline model = Claude Opus 4.8 (ADR-008), but the harness runs
  the same labeled set against Sonnet 5 too** (owner-considered, 2026-07-21): the cost delta
  at this volume is cents, so accuracy — the product (criterion 2) — wins, *but* the swappable
  `Categorizer` interface makes an A/B nearly free, turning "cheaper model?" into a measured
  decision this slice rather than a deferred maybe. If Sonnet 5 matches Opus within noise,
  downgrade + supersede ADR-008; else the original call is confirmed with evidence.
  Budget-posture check (first paid-per-use AI service — expected <$1/mo, ceiling unaffected).
- **Scope out:** review-queue UI (Slice 7); merchant-rule *creation* (Slice 7 — this
  slice only reads rules, so the table starts empty and everything goes to the LLM).
- **⚠ Open decisions:** confidence threshold default (proposal: 0.8, tuned against the
  eval set during the slice); prompt shape iterations recorded in the eval harness, not
  ad-hoc.
- **Exit criteria:** ☑ a real import ends fully categorized within ~2 min (NFR-2.2) — **met
  2026-08-03: 8/8 in ~24s**, comfortably inside budget ☑ DLQ path verified end-to-end
  (2026-08-02 — unforced, a *real* failure: DLQ received the message,
  `ledgerly-dev-categorize-dlq` alarm went to ALARM on the 19:39 datapoint, and all 8
  transactions stayed Uncategorized) ⊘ eval harness reports a baseline accuracy number per
  model — **deferred by owner**, see [B-8] ☑ docs current (threshold stays 0.8; ADR-008
  **amended** 2026-08-03 for the forced model change).
- **Completion notes:** _🔨 **deployed but not working.** Code merged (#25) and deployed to dev
  **and prod** by the pipeline on 2026-07-21 — the earlier "not yet deployed" note was wrong; the
  deploy run succeeded end to end and nobody checked. Live-tested 2026-08-02, which is when the
  real state surfaced. Local gates green: **164 backend tests** (was 124) + **13 frontend**;
  ruff clean; `cdk synth` green dev + prod._

  - **⛔ The pipeline has never successfully categorized anything.** Every categorizer invocation
    since deploy fails with
    `AccessDeniedException: anthropic.claude-opus-4-8 is not available for this account`.
    This is **account-level Bedrock model access**, not IAM and not a code defect — confirmed by
    invoking the model directly with admin credentials outside the Lambda and getting the same
    denial, for **both** Opus 4.8 and Sonnet 5. `get-foundation-model-availability` reports
    `agreementAvailability: NOT_AVAILABLE`: no model-access agreement was ever accepted on the
    account. **Owner action** (accepting commercial terms, so not automatable):
    `bedrock create-foundation-model-agreement --model-id anthropic.claude-opus-4-8 --offer-token …`,
    or the Bedrock console's *Model access* page. Because the grant is **account-level**, one
    acceptance fixes dev *and* prod at once. Prod carries the identical broken config but its table
    is empty (0 items), so nothing has exercised it and there is no stranded data there.
  - **Process lesson — this is the real finding.** The slice was marked code-complete with three
    ☐ live criteria and the note "deploy + live smoke land via the pipeline on merge (Option A)."
    The pipeline deploys code; it does not *exercise* it. A green deploy was silently treated as
    evidence the feature worked, and the gap went unnoticed for 12 days. **Option A is fine for
    shipping and insufficient for verifying** — a slice with live exit criteria is not done until
    someone runs them against the deployed stack.
  - **☑ What live-testing did prove.** Everything up to the Bedrock call is sound. A synthetic
    8-row Chase CSV driven through presign → S3 → importer persisted 8/8 rows with correct natural
    keys and enqueued them. The failure path then behaved exactly as designed: 3 receives at
    precisely 360s apart (`VisibilityTimeout` 360 × `maxReceiveCount` 3), then the message moved
    to `ledgerly-dev-categorize-dlq` with all 8 keys intact, the **DLQ-depth alarm fired**
    (OK → ALARM on the 19:39 datapoint, threshold 1), and **all 8 transactions stayed
    `categoryStatus: uncategorized` with a NULL `categoryId`**. That is FR-3.5's core promise
    proven on real infrastructure: a total model outage leaves transactions *un-filed*, never
    *mis-filed*. Note the DLQ takes ~18 min to fill, which is the correct trade-off but worth
    knowing before watching a queue and concluding nothing is happening.
  - **⚠ Stranded data → [B-7], a Slice 6 blocker.** Dev holds 153 real transactions from the
    Slice-4 imports, all uncategorized. The importer only enqueues rows it *newly added*, and
    ADR-012 idempotency means re-uploading adds 0 rows and enqueues 0 — so no re-import can ever
    fix them. Slice 6's dashboard would render every category at $0 against real data. Needs a
    re-drive path before the dashboard is worth looking at.
  - **Test-data note:** the 8 synthetic rows live under `accountId = slice5-smoke-checking`, kept
    deliberately separable from real data. Left in dev on purpose — until [B-7] lands they are the
    *only* categorized transactions in the table, which makes them useful for Slice 6 dashboard
    work. Delete whenever they stop being useful (query `accountId = slice5-smoke-checking`).

### Slice 5 — resolution (2026-08-03) ✅

**Closed.** The blocker was resolved by changing model, not by gaining access to Opus 4.8.

- **Root cause was account-tier eligibility, not a missing agreement** — see the ADR-008
  amendment for the full evidence. The owner accepted the Opus 4.8 agreement and invocation was
  still denied; Sonnet 5 behaved identically as a control. Invocable on this account:
  Haiku 4.5 / Sonnet 4.5 / Sonnet 4.6. Denied: Opus 4.7 / Opus 4.8 / Sonnet 5.
- **Categorizer switched to Claude Sonnet 4.6** (#41). Interim; revisit → Sonnet 5 if the owner's
  frontier-tier request is granted. Cost was not the deciding factor — the whole backlog is ~$0.09
  on Sonnet 4.6 vs ~$0.03 on Haiku 4.5, both noise against the $10/month ceiling (NFR-1.1).
- **Exit criterion 1 met by redriving the DLQ.** `sqs start-message-move-task` returned the
  original failed message to the queue; the categorizer picked it up and wrote **8/8 in ~24
  seconds** — the same message that had failed 3× against Opus 4.8. That is a clean demonstration
  of the DLQ's purpose: no data lost, no re-import needed, just fix the cause and redrive.
- **Accuracy on the smoke set: 8/8 correct**, with confidence that looks genuinely calibrated
  rather than uniformly high:

  | Merchant | Category | Confidence |
  |---|---|---|
  | NETFLIX.COM | Subscriptions | 0.99 |
  | PAYROLL DEPOSIT ACME CORP | Income | 0.99 |
  | CITY UTILITY | Utilities | 0.99 |
  | CHIPOTLE | Dining Out | 0.98 |
  | SAFEWAY | Groceries | 0.97 |
  | SHELL OIL | Transportation | 0.95 |
  | AMAZON MKTPL | Shopping | 0.85 |
  | WALGREENS | Health | 0.80 |

  (Merchant names are generic examples; the confidences are as measured.)

  The model is *least* confident exactly where a human would be: Amazon (sells everything) and
  Walgreens (Health vs Shopping). That is early evidence the 0.8 threshold is in a sensible
  region — though 8 hand-made rows is a smoke test, not the eval baseline ([B-8] still stands).
- **⚠ Boundary behaviour worth knowing:** Walgreens scored *exactly* 0.80 and was auto-filed with
  `needsReview: false`, so the threshold comparison is **inclusive (`>=`)**. Anything landing
  precisely on the line auto-files rather than going to review. Confirm that is the intent when
  Slice 7 sizes the review queue.
- **Prompt/tool contract survived the model change.** Validated against live Bedrock *before*
  deploying (per the new "deployed ≠ working" convention): Sonnet 4.6 honours the forced-tool
  schema, and on a deliberately unrecognizable vendor returned `categoryId: null, confidence: 0.0`
  — declining rather than guessing, which is exactly the input `decide_llm` maps to
  `uncategorized`.
  - **Pure core (`core/categorize/`)** — the `Categorizer` interface (swappable model seam,
    ADR-008) + the §3.2 decision matrix (`decide_rule_hit`/`decide_llm`: threshold → auto vs
    kept-guess-with-review; null/invalid id → uncategorized+review, nothing mis-filed, FR-3.5)
    + the prompt/structured-output contract (forced-tool schema, robust parse). `core/merchant_rules.py`
    (RULE# read seam, FR-3.4 — read-only this slice) + GSI1/GSI2 key helpers + `auto` status in
    `core/transactions.py`.
  - **Adapters** — `bedrock.py` (`BedrockCategorizer` via **boto3 `invoke_model`**, not the
    `anthropic` SDK — preserves zero-runtime-deps); `dynamo.py` grew `list_category_choices`,
    `get_rule` (AP 13), `get_transaction`, and `apply_categorization` (AP 10 — correction-preserving
    conditional update + GSI maintenance); `sqs.py` best-effort enqueue (a failed enqueue never
    fails a persisted import, FR-3.5).
  - **Lambdas** — `functions/categorizer` (SQS-triggered, merchant-rule-first → batched Bedrock,
    partial-batch-failure reporting → DLQ; idempotent replay is a no-op). Importer now enqueues
    the newly-added rows.
  - **Infra** — `CategorizationConstruct` (SQS + DLQ maxReceive 3 + DLQ-depth alarm + categorizer
    Lambda + Bedrock IAM scoped to the one model). The architecture diagram **already depicted
    this exact async pipeline** (queue → categorizer → Bedrock + DLQ), so no re-render — same as
    Slice 4's ingest flow.
  - **Eval harness (`backend/eval/`)** — pure scoring (`harness.py`, unit-tested) + a `label`/`score`
    CLI implementing the owner-agreed "you draft, I confirm" flow, A/B'ing Opus 4.8 vs Sonnet 5.
  - **⚠ Live finding → ADR-008 note:** Opus 4.8 (and Sonnet 5) are **INFERENCE_PROFILE-only** on
    Bedrock, so `BEDROCK_MODEL_ID` is the inference-profile id `us.anthropic.claude-opus-4-8` and
    the IAM grant covers profile + foundation-model ARNs. Threshold stays **0.8** (owner-approved),
    to be tuned against the eval baseline. **Owner input still needed:** a labeled sample of real
    (anonymized-enough) transactions to draft → confirm → score for the baseline number.

### Slice 6 — Budgets & at-a-glance dashboard 🔨 (merged, live exit criteria open)

- **Goal:** the product's reason to exist: budget vs. actual per category for any cycle,
  in one glance.
- **Scope in:** **[B-7] `POST /transactions/recategorize` first — do this before the dashboard**
  (owner-approved 2026-08-03, see below); budget amounts per category per cycle
  (`PUT /cycles/{id}/budgets/{cat}`, FR-4.3) + editing UI; cycle summary endpoint (budgets +
  windowed transactions, aggregated — architecture §3.3); dashboard screen: per-category budget
  vs. actual, totals (in/out/remaining), drill-down to transactions (GSI1), past-cycle picker
  (FR-5.3); responsive layout verified on a phone (FR-5.4); NFR-2.1 (<2s) and NFR-7.1
  (no-scroll desktop glance) checked against the deployed app.
- **⛔ Prerequisite — [B-7], the recategorize endpoint.** Dev holds **153 real transactions**
  that are permanently uncategorized: the importer enqueues only rows it *newly added*, and
  ADR-012 idempotency means re-uploading the same export adds 0 rows and enqueues 0. Build a
  `POST /transactions/recategorize` endpoint over a date window that re-enqueues matching
  transactions, and run it once over the Slice-4 backlog.
  - **Why the endpoint and not a one-off script** (owner-approved): Slice 7's review queue needs
    exactly this capability anyway ("recategorize these"), so building it once serves both. A
    throwaway script would be discarded and rebuilt.
  - **It is nearly free to build.** `enqueue_categorization(sub, keys)` already exists, the
    categorizer is idempotent and correction-preserving (AP 10), and `query_transactions` already
    does the date-window read. The endpoint is a thin handler over parts that all exist.
  - **Do it first.** Against today's data the dashboard renders every category at $0 with 153
    rows under "Uncategorized" — the product's core screen demoing empty on real data. Building
    the dashboard against uncategorized data also means never seeing whether the *layout* works
    with realistic category distribution.
  - Only the 8 synthetic `slice5-smoke-checking` rows are currently categorized; they exist
    precisely so there is *some* real categorized data to develop against until this lands.
- **Scope out:** trends across cycles (parking lot); FR-4.5 archive-reassignment (stays Slice 7,
  where it can be wired to real transactions); the app-wide visual pass ([B-3] — this slice styles
  the dashboard only).

#### Dev-data reality, surveyed at slice start (2026-08-07)

The dev table holds **153 uncategorized real transactions** (one checking account: 59 in 2026-06,
94 in 2026-07) and the **8 auto-categorized synthetic rows** (`slice5-smoke-checking`,
2026-08-01/02). **No `BUDGET#` items exist at all.** Two consequences that shape the build order:

1. **All real data is in past cycles.** The profile's cadence history is monthly from
   2026-07-01, then **biweekly** (anchor 2026-07-24) effective 2026-08-01 — a Slice-3
   smoke-test artifact — so *today's* cycle is `08-07 → 08-20` and holds **zero** transactions.
   Even with [B-7] fully backfilled, the default dashboard screen would render empty on dev.
   **The past-cycle picker (FR-5.3) is therefore load-bearing for verification, not a trailing
   nice-to-have** — build it alongside the dashboard, not after it.
2. **Budget amounts are owner input.** Budget-vs-actual can't be verified until amounts exist
   for `M#2026-06` / `M#2026-07`; entering them through the new UI *is* part of the smoke test.

- **⚠ Open decisions — all resolved with the owner 2026-08-07:**
  1. **Recategorize scope: uncategorized-only by default, with an explicit
     `includeCategorized: true` opt-in.** A mistyped window can't disturb auto-filed rows, and
     the opt-in is the exact capability Slice 7's review queue needs — building it now is what
     made "endpoint, not script" worth it. (AP 10 is correction-preserving regardless, so
     `confirmed`/`corrected` rows survive either path.)
  2. **Dev cadence reverted to monthly.** The biweekly entry is a Slice-3 smoke-test leftover,
     not a real preference. Note the app's own `plan_cadence_change` is
     effective-*next*-cycle by design (FR-4.2), so reverting through the API would leave the
     artifact in history — the fix is a direct edit of the dev `PROFILE` item's `cadences[]`
     (dev-only test-data cleanup, recorded here rather than done silently). Result: `M#2026-06`
     and `M#2026-07` become clean monthly cycles full of real data, and the current cycle
     (`M#2026-08`) holds the 8 smoke rows.
  3. **Dashboard gets a real design pass — dashboard only.** NFR-7.1 ("understandable from one
     screen without scrolling on desktop") is a *design* requirement, not a layout accident, so
     the core screen is built properly: category rows with budget/actual bars, over-budget
     states, a totals band, responsive breakpoints. Verified in a real browser via the Playwright
     MCP. [B-3]'s app-wide pass stays deferred; the other panels are untouched.
  4. **No new ADR for the recategorize route** — it is existing AP 6 (date-window query) plus the
     existing `enqueue_categorization` seam, with no new design. It **is** a new API route, so
     architecture §2.5's AP→route table gets the row (doc update, not a decision record).
- **Folded in from the backlog:** **[B-6]** — pin `infra/requirements.txt` to compatible-minor
  bounds. Its trigger was "the next infra-touching slice", and this slice adds Lambdas and routes.
  Closes the gap where a locally-reviewed `cdk diff` and CI's deployed template can be synthesized
  by different `aws-cdk-lib` versions (ADR-004's review habit depends on them matching).
- **Exit criteria:** ☐ [B-7] the 153 backlog transactions are categorized via the new endpoint
  ☐ owner answers "where is my money going, am I over anywhere?" from one deployed screen
  ☐ works on phone browser ☐ past cycles viewable (and *used* — June/July are where the real
  data lives) ☐ budget amounts settable per category per cycle, and an over-budget category
  reads as over at a glance ☐ dashboard renders < ~2s (NFR-2.1) with no desktop scroll (NFR-7.1)
  ☐ docs current.
- **⚠ Verify live, not just deployed.** Per the convention added after Slice 5: a green deploy is
  not evidence the feature works. Every ☐ above is checked against the deployed stack.
- **Completion notes:** _🔨 code-complete 2026-08-07; live exit criteria open until the pipeline
  deploys on merge. Local gates green: **216 backend tests** (was 164) + **19 frontend** (was 13);
  ruff clean; `cdk synth` green dev + prod; `/security-review` no findings._
  - **[B-7] `POST /transactions/recategorize`** — the re-drive path, built first as agreed.
    Default scope is `uncategorized` only; `includeCategorized: true` widens it to `auto` rows.
    **The design point worth remembering:** the categorizer *already* skipped anything not
    `uncategorized` (that skip is what makes SQS redelivery free), so the opt-in could not be a
    filter at the enqueue site — it had to travel in the message as a `force` flag and be honoured
    by the consumer. Owner `confirmed`/`corrected` statuses are excluded from both scopes, so
    AP 10's correction guard is never even exercised.
  - **Budgets + summary.** `core/budgets.py` holds both the budget item and — deliberately —
    the whole dashboard aggregation, AWS-free, because the arithmetic the owner reads and trusts
    should be unit-testable without any AWS. `adapters/dynamo.py` gained `list_budgets` (AP 4),
    `put_budget`/`delete_budget` (AP 5), `first_transaction_date` (AP 15's lower bound);
    `core/cycles.py` gained `previous_cycle`/`recent_cycles` for the picker. New `api_cycles`
    Lambda serves `GET /cycles`, `GET /cycles/{cycleRef}/summary`,
    `PUT /cycles/{cycleRef}/budgets/{categoryId}`.
  - **Implementation call (no ADR — recorded in architecture §2.5):** a cycle is addressed in the
    API by `current` **or any ISO date inside it**, never the raw cycle ID. Cycle IDs contain a
    `#` (`M#2026-07`) that must be percent-encoded to survive a URL, and a client that got the
    encoding wrong would silently address a *different, nonexistent* cycle — budgets written under
    a bogus ID would persist and never be read back. Resolving a date through the cadence history
    means the server derives the canonical ID, so an unroutable cycle cannot be addressed at all.
  - **Aggregation semantics** (pinned by tests, since they are what "actual" *means*): spend is
    the **negated net**, so a refund reduces spend instead of inflating both sides; a synthetic
    **Uncategorized row** carries unfiled money, without which it would vanish from the one screen
    whose job is "where did my money go" and the totals would stop reconciling against the bank;
    `remaining` counts **only budgeted categories**, since spend in an unbudgeted category is not
    over-spend against a plan that was never made.
  - **Clearing a budget deletes the item** rather than storing zero — "no target" is the item's
    absence (§2.3), and a stored `0` would render as a $0 budget that everything is instantly over.
  - **Dashboard design pass** (owner decision 3). Real stylesheet rather than inline styles,
    because the layout needs media queries (FR-5.4) and `:hover`/`:focus` — neither expressible
    inline — still with zero CSS dependencies. Verified in Chromium via the Playwright MCP against
    realistic data (15 categories, a 94-transaction month): **the full band + 15 rows fit a
    1440×900 viewport with ~180px to spare**, so NFR-7.1's no-scroll claim holds with real
    category counts; the phone layout (390×844) reflows to two lines per row with no horizontal
    scrolling. `styles.ts` `main` widened 640→880px so rows keep name · bar · spent · budget ·
    remaining on one line — the only shared-style change; [B-3]'s app-wide pass stays deferred.
  - **[B-6] closed.** `infra/requirements.txt` pinned to compatible-minor
    (`aws-cdk-lib>=2.263.0,<2.264`, `constructs>=10.8.1,<10.9`). Found *and fixed* the drift it
    warned about: the local infra venv was on **2.261.0**, below the file's own floor, so local
    `cdk diff` and CI were provably synthesizing with different libraries. Upgraded the venv and
    diffed both templates — **no property drift** (the only deltas were the SPA asset hash from
    this slice's own frontend build, and CDK's version-stamped analytics blob).
  - **Dev data fix (decision 2):** the stray biweekly cadence was removed by direct edit of the
    `PROFILE` item — prior value
    `[{monthly, 2026-07-01}, {biweekly, anchor 2026-07-24, from 2026-08-01}]`, now monthly only.
    The API path could not do this: `plan_cadence_change` is effective-*next*-cycle by design
    (FR-4.2), so reverting through it would have left the artifact in history.

### Slice 7 — Review queue, corrections & transaction management ⬜

- **Goal:** close the human-in-the-loop learning circle: triage low-confidence items,
  correct anything, and have corrections teach the system (FR-3.4).
- **Scope in:** review queue UI (GSI2) with quick confirm-or-correct (FR-6.3);
  re-categorize from list + drill-down (FR-6.2) with optimistic UI (NFR-2.3); correction
  writes merchant rule (architecture §3.4) — categorizer starts getting rule hits;
  recent corrections as few-shot examples in the prompt; transaction filters/search
  (date, category, amount, text — FR-6.1); category archive completes FR-4.5
  (reassignment choice wired to real transactions).
- **Scope out:** nothing carried forward — this completes the FR-3/FR-6 surface.
- **⚠ Open decisions:** none expected.
- **Exit criteria:** ☐ correcting a transaction visibly improves the next import (rule
  hit) ☐ review queue triage feels fast (NFR-2.3) ☐ filters work ☐ archive requires
  reassignment choice ☐ docs current.
- **Completion notes:** _—_

### Slice 8 — v1 hardening + first real cycle ⬜

- **Goal:** cut over to real use and start the clock on the success criteria.
- **Scope in:** prod promotion of the full app; owner runs the first **real check-in
  ritual** on prod (import → triage → dashboard) with actual bank data; measure: ritual
  time (NFR-7.2 <15 min), categorization accuracy (criterion 2 baseline), billing
  actuals vs. ceiling (criterion 4); fix the sharp edges that real use surfaces; seed
  `ledgerly-evaluation.md` with the v1 measurement plan + first data points.
- **Security hardening carried from Slice 1's review (financial-data posture):**
  - SPA auth-token storage — move off `localStorage` (XSS-exfiltration risk for the 30-day
    refresh token); evaluate in-memory + silent renew or a token-handler pattern. May
    warrant an ADR when the approach is chosen.
  - ☑ *(done in Slice 10, ADR-016)* CloudFront **security response headers** — add a
    `ResponseHeadersPolicy` (CSP tuned to the Cognito domain + API origin, HSTS, `X-Frame-Options: DENY`, `X-Content-Type-Options`).
  - ☑ *(done in Slice 10, ADR-016)* **Require MFA** on the Cognito pool (was `OPTIONAL`).
- **Scope out:** anything that looks like a new feature → parking lot.
- **⚠ Open decisions:** whether a custom domain is wanted for daily use.
- **Exit criteria:** ☐ owner completes a real cycle ritual on prod ☐ evaluation doc
  live with first metrics ☐ retrospective beat done ☐ docs + CLAUDE.md phase marker
  flipped to "v1 in real use — evaluation running".
- **Completion notes:** _—_

### Slice 9 — Plaid Sandbox ingest ✅ (proposed 2026-11-14, started 2026-11-15, complete 2026-11-16)

- **Goal:** link a Plaid Sandbox bank from the SPA, sync its transactions into the existing
  pipeline, and see them categorized on the dashboard — with nothing downstream of ingest changed.
- **Key refs:** ADR-014 (Accepted 2026-11-15) · architecture §1.2 (Ingest seam), §1.3, §4.3 · ADR-012 ·
  `PLAID_PLAN.md` (Plaid build-kit state: human tasks, test steps).
- **Scope in:** `api_plaid` Lambda (`POST /plaid/link-token`, `/plaid/exchange`, `/plaid/sync`) ·
  `plaid_sync` worker · `adapters/plaid.py` (stdlib HTTP) + `core/plaid_normalize.py` · two
  Secrets Manager secrets · `PLAIDITEM#` / `PLAIDTXN#` items · sync recorded as an `IMPORT#` ·
  added / modified / removed handling · **pending transactions** stored, flagged, counted in spend
  with a pending amount in the cycle summary, and merged into their posted row · "Bank
  connection" panel (connect, Sync now, accounts with last-synced balance) · `dev` stage only.
- **Scope out:** Plaid Production and any real bank · webhooks and schedules · reconnect (update
  mode) · OAuth redirect handling · Enrich, Balance, Identity calls · CSV/Plaid cross-source
  dedupe · any change to the categorizer or cycles; budgets and dashboard change only to carry
  and show the pending amount.
- **Decisions (owner, 2026-11-15):** ADR-014 accepted as written — Secrets Manager · dedupe/
  mutation rules · "Sync now" trigger · CSV stays · pending transactions count toward "spent" ·
  Sandbox rows share the `dev` table, tagged for purge.
- **Exit criteria (all against the deployed `dev` stack):** ☑ link First Platypus Bank with
  Plaid's test login from the SPA ☑ first sync lands transactions, they categorize, and they show
  on the dashboard ☑ a second sync adds 0 ☑ added, modified and
  removed exercised live with `user_transactions_dynamic` (Tartan Bank, driven by direct API-event
  invokes as the Sandbox user): a sync applied 294 Plaid `modified` + 37 added; after
  `/transactions/refresh`, 18 added and 14 pending→posted merges (Plaid `removed` + posted
  `added`, folded into one row). ◐ "a category correction survives a `modified`" is unit-tested
  only — there is no correction UI until Slice 7 ☑ access token and API keys appear in no log line, no API response and
  no table item ☑ `prod` synth contains no Plaid resources ☑ month-to-date bill checked ($0.0003,
  2026-11-16) ☑ docs current (architecture v1.8 §1.2/§1.3/§2.4/§2.5/§4.3; diagram already shows
  Plaid from #61 and this PR changed no system shape; ADR-014 Accepted, ADR-015 added).
- **Completion notes (2026-11-16):**
  - **Shipped in two PRs.** #61: backend (link token, exchange, buffered sync worker, Secrets
    Manager, `PlaidConstruct`). #62: the Bank connections panel (pre-initialized Link, Connect,
    Sync now, Reconnect in update mode, Disconnect via `/item/remove`), `GET /plaid/items`,
    `DELETE /plaid/items/{itemId}` and update-mode link tokens (paths owner-confirmed), pending
    shown on the dashboard, the `/review-pr` blind-review harness, and a Cognito logout fix.
  - **Two owner decisions → ADR-015:** loan-account rows are left out of the dashboard figures
    (stamped `accountType`, sticky); Sandbox data lives under a dev-only Cognito Sandbox user.
    The 701 Sandbox items already in the owner's partition were deleted with an owner-approved,
    fingerprint-bound script (`backend/ops/purge_plaid_sandbox.py`); 184 real items remain.
  - **Verified live** through the real UI (Playwright) as the Sandbox user; Plaid build-kit
    acceptance round 1 PASS (`PLAID_PLAN.md`). Persona 2 (`user_good`) shows the next gap:
    transfers between own accounts count as spend → Slice 7's Transfer category.
  - **Gotchas:** the agent cannot `cdk deploy` without an exact-match allow rule ([B-10]); a
    `!` command from another device is chat text; `react-plaid-link` 5 keeps the old handler
    `ready` while a new token loads (one keyed hook per token); Cognito `/logout` needs
    `client_id` + `logout_uri`, not OIDC's parameters.
  - **Deferred, routed:** review findings → [B-11]; webhooks (replacing Sync now), Production,
    OAuth → a future Plaid slice.

---

## Post-MVP parking lot

> Everything deferred lives here and *nowhere else*, so the slice sections stay honest.
> (Mirrors requirements §3 "Deferred"; this list carries the delivery-order notes.)
>
> **Scope note:** this parking lot is for **post-MVP *features*** (requirements §3). Smaller
> build-time observations — papercuts, tech-debt, UX rough edges noticed mid-slice — live in
> **`ledgerly-backlog.md`** and get triaged from there into a slice, into this parking lot, or
> dropped. The two don't overlap: features here, loose observations there.

- ~~**Plaid live bank connection**~~ — promoted: Sandbox in Slice 9 (ADR-014), Production on the
  free trial in Slice 10 (ADR-016). Plaid webhooks, which would replace "Sync now", are still open.
- **Month-over-month trends** — cheapest promotion; mostly queries + dashboard work once
  months of data exist. Trigger: 2–3 months of real data in the system. Note: first new
  event subscriber → introduces EventBridge per ADR-009's recorded trigger.
- **Recurring/subscription detection** — needs several months of data to be meaningful.
- **Alerts/notifications** — pulls in email/push infrastructure; do after budgets feel
  trustworthy.
- **Savings goals** — after trends.
- **Ask-my-finances chat** — richest AI-agent learning surface; do when the data layer is
  stable and worth conversing with.

---

## Change log

| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-07-12 | Initial roadmap scaffold: P0/P1 phases, slice-1 candidate, parking lot from interview |
| 0.2 | 2026-07-13 | P0 complete: requirements approved v1.0 (two amendments); P1 marked next |
| 0.3 | 2026-07-13 | P1 architecture approved (v1.1, ADR-002…009); v1 sliced into slices 1–8 (walking skeleton first); diagram-as-code principle added |
| 0.4 | 2026-07-13 | Slice roadmap owner-approved; P1 marked complete. Diagram-as-code skill removed from the plan — it's a portable side deliverable for the project-starter kit, not Ledgerly scope |
| 0.5 | 2026-07-14 | Slice 1 ✅ deployed to dev (walking skeleton, all exit criteria met). ADR-010 (dedicated account) added. CI/CodeQL/Dependabot + AWS account guard landed ahead of roadmap; Slice 2 narrowed to the deploy pipeline. Slice-1 security review's deferred items folded into Slice 8 |
| 0.6 | 2026-07-15 | Slice 2 ✅ deployed (OIDC deploy pipeline + prod promotion). ADR-011 added. `Ledgerly-cicd` + `Ledgerly-prod` stacks created; reusable `checks.yml`; moto + vitest tests close the Dependabot-wave coverage gap. Both exit criteria verified end-to-end (dev auto-deploy, prod on manual approval) |
| 0.7 | 2026-07-17 | Slice 3 🔨 code-complete, PR open (categories CRUD + settings cadence UI + `core/cycles.py` engine, 69 backend/5 frontend tests). Deploy via pipeline on merge (Option A — no workstation deploy), so deploy/smoke-test exit criteria stay open until then. `/code-review medium` trialled and adopted as advisory step 3 of `/wrap-slice`. No new ADR (design covered by architecture §2.4/§2.6) |
| 0.8 | 2026-07-19 | Slice 3 ✅ deployed (dev + prod via pipeline on merge of #21). All exit criteria met: owner smoke-tested dev, unauth/bad-token → 401 verified. Next: Slice 4 — CSV import (needs owner's sample bank CSVs at start) |
| 0.9 | 2026-07-19 | Slice 4 🔨 code-complete: CSV import end-to-end (presigned upload → S3 → import Lambda → transactions), FR-2.1–2.5. ADR-012 (natural key incl. balance) + ADR-013 (account label at upload) recorded from the owner's real exports; architecture → v1.4. New `IngestConstruct`; 124 backend + 13 frontend tests. Deploy + live smoke-test via pipeline on merge (Option A) — those exit criteria stay open until then |
| 1.0 | 2026-07-21 | Slice 4 ✅ deployed (PR #23 merged); owner smoke-tested live — same-file re-upload 0 added, overlapping export only new rows added (FR-2.2 confirmed end-to-end). All exit criteria met. `ledgerly-backlog.md` introduced (build-time observation inbox); B-1 (account picker, from the smoke test), B-2 (txn pagination/window), B-3 (frontend visual pass) seeded. Next: Slice 5 — AI categorization pipeline + eval harness |
| 1.3 | 2026-08-07 | Slice 6 🔨 code-complete: [B-7] `POST /transactions/recategorize` (uncategorized-only by default, `includeCategorized` → a `force` flag the *categorizer* honours, since its own replay-skip would otherwise ignore re-runs); budgets per category per cycle (AP 4/5) + `GET /cycles/{cycleRef}/summary` (AP 4+6) + `GET /cycles` picker (AP 15); dashboard with a real design pass, browser-verified at 1440×900 (fits, NFR-7.1) and 390×844 (FR-5.4). Cycles are addressed by `current`-or-ISO-date, not raw cycle IDs (architecture §2.5 note; no ADR). [B-6] closed — infra pinned to compatible-minor, and the drift it predicted was real (local venv 2.261.0 vs the file's own 2.262.2 floor); no template drift after upgrading. Architecture → v1.6. 216 backend + 19 frontend tests. Live exit criteria open until the pipeline deploys on merge |
| 1.2 | 2026-08-07 | Slice 6 🔨 started. Dev-data survey at slice start found all real data sits in *past* cycles (59 June + 94 July, uncategorized) and dev's cadence is a stray biweekly from a Slice-3 smoke test → the current cycle is empty, making the FR-5.3 cycle picker load-bearing for verification. Four ⚠ decisions resolved with the owner: [B-7] recategorize = uncategorized-only with an `includeCategorized` opt-in; dev cadence reverted to monthly; a real design pass for the dashboard only ([B-3] still deferred); no ADR for the new route (architecture §2.5 route table updated instead). [B-6] (pin `infra/requirements.txt`) folded in — this is the next infra-touching slice. Exit criteria extended to cover budget editing, NFR-2.1 and NFR-7.1 |
| 1.1 | 2026-07-21 | Slice 5 🔨 code-complete: async AI categorization (SQS+DLQ → categorizer → Bedrock Claude Opus 4.8) + eval harness, FR-3.1–3.3/3.5. `core/categorize/` decision matrix + `merchant_rules` + `bedrock`/`sqs` adapters + `CategorizationConstruct`; 164 backend/13 frontend tests. Threshold 0.8 (owner-approved); harness A/Bs Opus 4.8 vs Sonnet 5 (owner-agreed, 2026-07-21). ADR-008 impl notes added (boto3 not `anthropic` SDK; Opus 4.8 is INFERENCE_PROFILE-only → `us.anthropic.…` id + profile/FM IAM grant). Deploy + live smoke + eval baseline via pipeline on merge (Option A) — those exit criteria stay open until then; owner's labeled sample still needed for the baseline number |
| 1.4 | 2026-11-16 | Slice 9 ✅ complete (#61 backend, #62 bank connections UI). Verified live on dev through the real UI as a dev-only Sandbox user; Plaid acceptance PASS. ADR-015 (loan accounts out of spend; Sandbox data under its own user); 701 Sandbox items purged from the owner's partition with the owner's approval. Merge cadence changed by the owner: a clean blind `/review-pr` + green CI merges without waiting (CLAUDE.md "Who merges"). Backlog [B-10] (dispatchable dev deploy), [B-11] (deferred review findings) |
| 1.5 | 2026-11-26 | Slice 10 🔨 started: Plaid Production on prod on the free trial (ADR-016, Proposed): per-stage Plaid environment check, OAuth return page, 730 days of history, MFA required, CSP, [B-11] token race fixed. Transfer category follows in its own PR. |
| 1.6 | 2026-11-26 | Slice 10: Transfer category from Plaid's own `personal_finance_category` label (ADR-017, Proposed); transfers left out of the dashboard. |
| 1.7 | 2026-12-02 | Slice 10 live on prod: #67 merged and deployed (ADR-016/017 Accepted 2026-12-01), owner signed in with TOTP and linked their checking through Plaid Production. Wrap-up PR fixes two review nits (new categories listed after Transfers; a bank return lost when the sign-in had lapsed) and logs [B-13]. |
| 1.8 | 2026-12-25 | Doc fixes only, no scope change: Slice 3, 4 and 6 headings match the status board, Slice 6 links #44, Slice 8 marks the two security items Slice 10 finished, and the parking lot shows Plaid as promoted. |
