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


| Case                    | Company               | Purpose                                |
| ----------------------- | --------------------- | -------------------------------------- |
| `baseline_coherent`     | Ridgeline Softworks   | All docs agree; full metrics + 3 risks |
| `conflict_arr_mismatch` | Harbor Stack Systems  | ARR $42M vs $39M planted conflict      |
| `sparse_corpus`         | Northwind Ledger Co   | Thin teaser; must not invent metrics   |
| `adversarial_ai_native` | PromptWrap Analytics  | Marketing vs engineering AI claims     |
| `messy_real_world`      | Summit Ledger Systems | Noisy formatting / mixed units         |


Each case has:

- `docs/` — source `.txt` files
- `expected.json` — ground truth (hand-authored)
- `case_config.json` — `company` name + `docs_dir`



## Adding a new case

1. Create `evals-2/cases/<name>/` with `docs/`, `case_config.json`, `expected.json`
2. Use a **unique fictional company name** in `case_config.json`
3. Author documents and `expected.json` by hand (do not auto-generate the answer key)
4. Run: `python evals-2/run_evals.py --case <name>`



### `expected.json` fields

- `company` — must match pipeline output
- `fields` — numeric facts to check (dot-paths into `MemoReport` or memo-text search keys)
- `field_tolerances` — per-field relative tolerance (default 2%)
- `string_fields` — categorical / string checks (`exact` or `contains`)
- `ai_native_verdict_expected` — optional verdict ground truth (correctness)
- `completeness_threshold` — per-case schema completeness gate (default 0.85)
- `token_min` — total tokens must be **greater than** this (default `0`)
- `token_max` — total tokens must not exceed this (default `200000`)

## Scoring


| Metric           | What it checks                                             | Pass threshold                       |
| ---------------- | ---------------------------------------------------------- | ------------------------------------ |
| **Correctness**  | `fields`, `string_fields`, `company`                       | ≥ 80% of checks pass                 |
| **Completeness** | Required schema sections present and non-placeholder       | ≥ case threshold (default 85%)       |
| **Token usage**  | `total_tokens > token_min` and `total_tokens <= token_max` | Default: `> 0` and `<= 200000`       |
| **Groundedness** | LLM judge on assumptions citing `.txt` sources             | Informational (not a pass/fail gate) |


Set `EVAL_JUDGE_MODEL` in `.env` for the groundedness judge (see `.env.example`; recommended: `claude-opus-4-6`). Falls back to `MEMO_AGENT_MODEL` if unset.

Judge prompt is versioned in `judges/judge_manifest.json`.

## Reading a report

Reports are written to `evals-2/reports/<timestamp>/report.json`.

Per-case sections:

- **correctness** — `fields[]` with `expected` vs `actual` per fact
- **completeness** — `items[]` for required schema paths
- **token_usage** — counts from `run_meta.json` with min/max bounds
- **groundedness** — per-claim judge scores (`supported` / `partially_supported` / `unsupported`)

Stdout prints a compact table: correctness %, completeness %, groundedness %, tokens, pass/fail.

`reports/<timestamp>/` directories are gitignored.