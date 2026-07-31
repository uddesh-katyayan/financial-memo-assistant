# evals-2: Quality Eval Harness for AGENT_AUQUAN

Quality evals run the **real** pipeline (live LLM) against hand-authored golden cases and score outputs on:

1. **Correctness** — numeric and string fields vs ground truth
2. **Completeness** — required memo schema sections are filled (not placeholder/empty)
3. **Token usage** — cost and regression tracking
4. **Groundedness** (LLM judge) — whether cited assumptions are supported by source docs

## Quick start

```bash
# Fast iteration — deterministic scorers only (no judge API calls)
python evals-2/run_evals.py --skip-judges --case baseline_coherent

# Full harness including groundedness judge (requires ANTHROPIC_API_KEY)
python evals-2/run_evals.py

# Compare against committed baseline + token regression check
python evals-2/run_evals.py --compare-to evals-2/reports/baseline.json
```

## Calibrate groundedness judge

Before trusting judge scores in reports, calibrate against hand-labeled samples:

```bash
# Live API calibration
python evals-2/calibration/calibrate_judge.py

# Mock smoke test (no API key)
python evals-2/calibration/calibrate_judge.py --mock
```

1. Review / extend labels in `calibration/labeled_sample.json` (5 groundedness examples)
2. Run calibration — writes `calibration/calibration_results.json`
3. Reports set `judges_calibrated: true` when results exist and `judge_bundle_version` matches `judges/judge_manifest.json`

Re-run calibration when the groundedness judge prompt changes.

## Golden cases

| Case | Company | Purpose |
|------|---------|---------|
| `baseline_coherent` | Ridgeline Softworks | All docs agree; full metrics + 3 risks |
| `conflict_arr_mismatch` | Harbor Stack Systems | ARR $42M vs $39M planted conflict |
| `sparse_corpus` | Northwind Ledger Co | Thin teaser; must not invent metrics |
| `adversarial_ai_native` | PromptWrap Analytics | Marketing vs engineering AI claims |
| `messy_real_world` | Summit Ledger Systems | Noisy formatting / mixed units |

Each case has:
- `docs/` — source `.txt` files
- `expected.json` — ground truth (hand-authored)
- `case_config.json` — `company` name + `docs_dir`

## Adding a new case

1. Create `evals-2/cases/<name>/` with `docs/`, `case_config.json`, `expected.json`
2. Use a **unique fictional company name** in `case_config.json`
3. Author documents and `expected.json` by hand (do not auto-generate the answer key)
4. Run: `python evals-2/run_evals.py --case <name>`
5. After a deliberate prompt change, update `reports/baseline.json` intentionally

### `expected.json` fields

- `company` — must match pipeline output
- `fields` — numeric facts to check (dot-paths into `MemoReport` or memo-text search keys)
- `field_tolerances` — per-field relative tolerance (default 2%)
- `string_fields` — categorical / string checks (`exact` or `contains`)
- `ai_native_verdict_expected` — optional verdict ground truth (correctness)
- `completeness_threshold` — per-case schema completeness gate (default 0.85)

Legacy fields (`risks_expected`, `conflicts_expected`, `gaps_expected`) are ignored by scoring; remove from new cases.

## Scoring

| Metric | What it checks | Pass threshold |
|--------|----------------|----------------|
| **Correctness** | `fields`, `string_fields`, `company`, optional AI verdict | ≥ 80% of checks pass |
| **Completeness** | Required schema sections present and non-placeholder | ≥ case threshold (default 85%) |
| **Token usage** | Input/output tokens and LLM calls from `run_meta.json` | Informational; regression vs baseline |
| **Groundedness** | LLM judge on assumptions citing `.txt` sources | Informational (not a pass/fail gate) |

Optional: set `EVAL_JUDGE_MODEL` to use a different model for the groundedness judge (defaults to `MEMO_AGENT_MODEL`).

Judge prompt is versioned in `judges/judge_manifest.json`.

## Reading a report

Reports are written to `evals-2/reports/<timestamp>/report.json`.

Per-case sections:
- **correctness** — `fields[]` with `expected` vs `actual` per fact
- **completeness** — `items[]` for required schema paths
- **token_usage** — from `run_meta.json` for regression tracking
- **groundedness** — per-claim judge scores (`supported` / `partially_supported` / `unsupported`)

Stdout prints a compact table: correctness %, completeness %, groundedness %, tokens, pass/fail.

## Regression baseline

`reports/baseline.json` is the committed last-known-good summary. Update it intentionally after verified prompt improvements.

Token usage >20% above baseline **without** a `prompt_bundle_version` bump fails the run.

`reports/<timestamp>/` directories are gitignored; only `baseline.json` is committed.
