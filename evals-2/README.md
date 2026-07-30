# evals-2: Quality Eval Harness for AGENT_AUQUAN

Quality evals run the **real** pipeline (live LLM) against hand-authored golden cases and score outputs on correctness, completeness, groundedness, and token efficiency.

Deterministic scorers are fast and free. LLM judges add semantic checks but **must be calibrated** before their scores are trusted.

## Quick start

```bash
# Fast iteration — deterministic scorers only (no judge API calls)
python evals-2/run_evals.py --skip-judges --case baseline_coherent

# Full harness (requires ANTHROPIC_API_KEY)
python evals-2/run_evals.py

# Single case during development
python evals-2/run_evals.py --case conflict_arr_mismatch

# Compare against committed baseline + token regression check
python evals-2/run_evals.py --compare-to evals-2/reports/baseline.json
```

Optional: set `EVAL_JUDGE_MODEL` to a stronger model for judges (defaults to `MEMO_AGENT_MODEL`).

## Calibrate judges (required before trusting judge scores)

1. Review / extend hand labels in `calibration/labeled_sample.json`
2. Run calibration:

```bash
python evals-2/calibration/calibrate_judge.py
# or mock smoke test:
python evals-2/calibration/calibrate_judge.py --mock
```

3. Confirm `calibration/calibration_results.json` exists with `calibration_run_at` set

Re-run calibration when judge prompts change (`judges/judge_manifest.json`) or when you materially change the labeled set. Reports flag `judges_calibrated: false` until this step completes.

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
4. Run: `python evals-2/run_evals.py --case <name> --skip-judges`
5. After a deliberate prompt change, update `reports/baseline.json` intentionally

### `expected.json` fields

- `fields` — numeric facts to check (dot-paths into `MemoReport` or memo-text search keys)
- `field_tolerances` — per-field relative tolerance (default 2%)
- `string_fields` — categorical / string checks (`exact` or `contains`)
- `risks_expected` — planted risks with `keywords` for recall scoring
- `conflicts_expected` — planted cross-doc conflicts
- `gaps_expected` — fields that must **not** be fabricated (hard gate)
- `ai_native_verdict_expected` — optional verdict ground truth
- `schema_completeness_threshold` — per-case schema gate (default 0.85)

## Reading a report

Reports are written to `evals-2/reports/<timestamp>/report.json`.

Per-case sections:
- **correctness** — `fields[]` with `expected` vs `actual` per fact
- **schema_completeness** — `incomplete[]` lists empty/placeholder fields
- **completeness_recall** — which planted risks were found
- **conflict_recall** — whether planted conflicts appear in `data_inconsistencies`
- **gap_honesty** — `fabricated: true` is a **hard gate** failure
- **token_usage** — from `run_meta.json` for regression tracking

Stdout prints a compact table: correctness %, schema %, recall %, groundedness %, fabrication count, tokens, pass/fail.

## Hard gates (non-zero exit)

- Fabrication on any `gaps_expected` field (`sparse_corpus` is the canonical case)
- Schema completeness below case threshold
- Company name mismatch vs `expected.json`
- Token usage >20% above `reports/baseline.json` **without** a `prompt_bundle_version` bump

## Regression baseline

`reports/baseline.json` is the committed last-known-good summary. Update it intentionally after verified prompt improvements — not automatically.

Judge prompts are versioned in `judges/judge_manifest.json` (mirrors `agent_auquan/prompts/manifest.yaml`).

## Known limitations

- Judges use the same Anthropic client as the pipeline unless `EVAL_JUDGE_MODEL` is set.
- Citation checks are structural (file exists + optional snippet match); semantic groundedness requires calibrated judges.
- `reports/<timestamp>/` directories are gitignored; only `baseline.json` is committed.
