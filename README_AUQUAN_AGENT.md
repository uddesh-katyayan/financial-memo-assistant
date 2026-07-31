# AGENT_AUQUAN

Python pipeline that reads `.txt` deal documents and produces a structured IC credit memo (`output.json` + `memo.txt`).

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set your Anthropic API key:

```
ANTHROPIC_API_KEY=your-api-key-here
```

## Run

From the project root:

```bash
python starter.py run --company "Ridgeline Softworks" --docs-dir docs/
```

Equivalent:

```bash
python -m agent_auquan.cli run --company "Ridgeline Softworks" --docs-dir docs/
```

### CLI parameters

| Flag | Required | Default | Description |
|------|----------|---------|-------------|
| `--company` | Yes* | — | Company / deal name for the memo |
| `--docs-dir` | Yes* | — | Directory containing source `.txt` files |
| `--out-dir` | No | `out/` | Where outputs are written |
| `--model` | No | see below | Anthropic model id for this run |
| `--format` | No | — | Extra export format (repeatable). Today: `html` |
| `--quiet` | No | off | Suppress stage progress logs |

\* `--company` and `--docs-dir` are required unless you use `--case` (legacy eval case loader).

### Examples

```bash
# Default output directory (out/)
python starter.py run --company "Project Redwood" --docs-dir docs/

# Custom output path
python starter.py run --company "Ridgeline Softworks" \
  --docs-dir evals-2/cases/baseline_coherent/docs \
  --out-dir out/baseline

# HTML export in addition to JSON + text
python starter.py run --company "Project Redwood" --docs-dir docs/ --format html

# Override model for one run
python starter.py run --company "Project Redwood" --docs-dir docs/ \
  --model claude-opus-4-6
```

## Models and environment variables

Configuration lives in the project-root `.env` (loaded automatically via `python-dotenv`).

| Variable | Used by | Default | Purpose |
|----------|---------|---------|---------|
| `ANTHROPIC_API_KEY` | Agent + eval judge | — | **Required** for live runs |
| `MEMO_AGENT_MODEL` | Agent pipeline | `claude-sonnet-4-6` | Default model when `--model` is omitted |
| `MEMO_AGENT_MAX_OUTPUT_TOKENS` | Agent | `8192` | Max completion tokens per call (analyze/repair) |
| `MEMO_AGENT_MAX_LLM_CALLS` | Agent | unlimited | Hard cap on LLM calls per run |
| `MEMO_AGENT_MOCK_LLM` | Agent | off | Set to `1` for deterministic mock responses (no API) |
| `EVAL_JUDGE_MODEL` | evals-2 judge only | falls back to `MEMO_AGENT_MODEL` | Model for groundedness scoring in evals |

**Changing the default agent model:** set `MEMO_AGENT_MODEL` in `.env`, or pass `--model` on the CLI (CLI wins for that run).

**Changing models in code:** default constant is in `agent_auquan/llm.py` (`DEFAULT_MODEL`). Prefer `.env` or `--model` so you do not need code changes.

## Input

- Put one or more `.txt` files in `--docs-dir` (e.g. CIM excerpt, financials, product notes).
- Files larger than ~80k characters are truncated per file before extraction.
- The pipeline runs one extraction LLM call per document, then one synthesis call for the full memo (plus an optional JSON repair call).

## Output

Written to `--out-dir` (default `out/`):

| File | Description |
|------|-------------|
| `output.json` | Structured memo matching `agent_auquan/schema.py` |
| `memo.txt` | Human-readable 1-page memo |
| `run_meta.json` | Model, prompt bundle version, token usage, timings |
| `pipeline.log` | Stage-by-stage log |
| `memo.html` | Only when `--format html` is passed |

## Pipeline stages

1. **Clarify** — discover docs, record baseline assumptions  
2. **Ingest** — load and truncate `.txt` files  
3. **Extract** — per-document structured extraction (LLM)  
4. **Consistency** — deterministic cross-doc metric conflicts  
5. **Analysis** — synthesize memo JSON (LLM)  
6. **Render** — write JSON + text (+ optional HTML)  
7. **Export** — additional format plugins  

## Prompts

Prompts are versioned under `agent_auquan/prompts/` and registered in `agent_auquan/prompts/manifest.yaml`.

- **Extraction:** `prompts/extract_document/v1/`
- **Memo synthesis:** `prompts/analyze/v2/` (default)
- **JSON repair:** `prompts/repair_json/v1/`
- **Analyst brief (shared):** `prompts/shared/analyst_brief/v2.md`

Change prompt text in those files, or switch default versions in `manifest.yaml`. `run_meta.json` records which bundle version was used.

## Mock mode (no API key)

For local smoke tests:

```bash
MEMO_AGENT_MOCK_LLM=1 python starter.py run --company "Test Co" --docs-dir docs/ --out-dir out-mock
```

## Eval harness

Batch quality evals (correctness, completeness, token usage, groundedness judge) live in **`evals-2/`**. See [evals-2/README.md](evals-2/README.md).

```bash
python evals-2/run_evals.py --case baseline_coherent
```

## Tests

```bash
python -m pytest tests/test_agent_auquan.py tests/test_evals2.py -q
```
