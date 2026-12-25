# Categorization eval harness (Slice 5, NFR-5.3)

The measurement gate for AI categorization: accuracy is a **number**, not a vibe. It scores the
categorizer's predictions against the owner's ground truth, and A/Bs models so the Sonnet 4.6
vs Haiku 4.5 choice is decided on data. (The pair was Opus 4.8 vs Sonnet 5 until 2026-08-03; this
account can invoke neither, see the ADR-008 amendment.)

## Layout

- `harness.py` — pure scoring logic (predict via the production `decide_llm` rules → score vs
  truth). Unit-tested with a fake model in `tests/unit/test_eval.py`; no Bedrock in CI.
- `run.py` — CLI. Calls **live Bedrock**, so run it with the Ledgerly profile.
- `samples/labeled_set.example.json` — synthetic template showing the file format.

## The "you draft, I confirm" flow (owner-agreed)

Labeling with the same model we're grading is mildly circular, so the owner's corrections are
what make the set ground truth. The harness surfaces every draft for review — only the corrected
set counts as the baseline.

```bash
cd backend

# 1. Draft labels over an unlabeled set (owner reviews/corrects the output)
AWS_PROFILE=ledgerly-dev AWS_REGION=us-east-1 \
  python -m eval.run label --set eval/samples/my_set.json

# 2. …owner edits my_set.drafted.json: fix any wrong trueCategoryId, delete the _draft* fields…

# 3. Score the corrected set across both models
AWS_PROFILE=ledgerly-dev AWS_REGION=us-east-1 \
  python -m eval.run score --set eval/samples/my_set.drafted.json \
    --models us.anthropic.claude-sonnet-4-6 us.anthropic.claude-haiku-4-5-20251001-v1:0
```

Model ids are Bedrock **inference-profile** ids (`us.…`) — these models are
INFERENCE_PROFILE-only, so the bare foundation-model id won't invoke.

`score` prints accuracy, correct/total, review-rate, and uncategorized-count per model. The
baseline is Sonnet 4.6 (ADR-008 as amended); if Haiku 4.5 matches it within noise, that justifies a
cheaper model and a superseding ADL note. `--threshold` overrides the 0.8 default to see how the
auto-accept vs review split moves.

## Set format

```jsonc
{
  "categories": [{ "categoryId": "…", "name": "…" }],
  "transactions": [
    { "txnId": "…", "merchantNormalized": "…", "descriptionRaw": "…",
      "amountCents": -6231, "direction": "debit", "trueCategoryId": "…" }
  ]
}
```

Real sets are the owner's data — keep them anonymized-enough and out of anything shared. The
committed sample is synthetic.
