# AGENT_AUQUAN

IC credit memo pipeline for arbitrary `.txt` deal folders.

## Setup

```bash
cd /path/to/project-redwood-case
python3 -m pip install -r requirements.txt
cp .env.example .env   # set ANTHROPIC_API_KEY
```

### How long should a run take?

For the sample **`docs/`** folder (3 small `.txt` files), expect roughly **2–6 minutes** end-to-end on a live API:

| Phase | LLM calls | Typical time |
|-------|-----------|----------------|
| Clarify / ingest / consistency / render | 0 | &lt; 1 s |
| **Extraction** | 1 per `.txt` file (3) | ~30–90 s each |
| **Analysis** | 1 (+ optional 1 repair) | ~45–120 s |

So **4–5 API round-trips** run **sequentially** — nothing is wrong if the terminal looks idle for a minute per step. **`pipeline.log` is only written at the end**; use the progress lines printed during the run (or `--quiet` to hide them).

If it exceeds **~15 minutes** for 3 files, check network, API status, or try a faster model (`--model claude-haiku-4-5-20251001`).

## Run (live LLM)

From the project root:

```bash
python3 starter.py run \
  --company "Project Redwood" \
  --docs-dir ./docs \
  --out-dir ./out
```

Or:

```bash
python3 -m agent_auquan.cli run \
  --company "Project Redwood" \
  --docs-dir ./docs \
  --out-dir ./out
```

### Outputs in `--out-dir`

| File | Description |
|------|-------------|
| `output.json` | Structured memo (schema-valid) |
| `memo.txt` | Paste-friendly IC memo |
| `run_meta.json` | Model, prompt versions, timings, token usage, log lines |
| `pipeline.log` | Human-readable run log (stages, files, timings) |

### Mock run (no API key)

```bash
MEMO_AGENT_MOCK_LLM=1 python3 starter.py run \
  --company "Test" \
  --docs-dir ./docs \
  --out-dir ./out-mock
```

## Tests

```bash
MEMO_AGENT_MOCK_LLM=1 python3 -m pytest tests/
```

## Evals

Three archetype cases live under `evals/cases/` (baseline, cross-doc conflict, sparse corpus). Per-case expectations are in `case.yaml`; golden string checks are in `evals/golden/`.

**Mock (no API key, CI):**

```bash
python3 -m evals.run_evals --mock
```

**Live (golden string checks):**

```bash
python3 -m evals.run_evals --out evals/results
```

Run a single case via the main CLI:

```bash
python3 starter.py run --case baseline_coherent --out-dir ./out-eval
```

## Optional env (`.env`)

```env
ANTHROPIC_API_KEY=...
MEMO_AGENT_MODEL=claude-sonnet-4-6
MEMO_AGENT_MAX_LLM_CALLS=20
MEMO_AGENT_MAX_OUTPUT_TOKENS=8192
```

See `AGENT_BUILD_FLOW.md` for architecture; **`CODE_WALKTHROUGH.md`** for a full step-by-step code tour with design alternatives.
