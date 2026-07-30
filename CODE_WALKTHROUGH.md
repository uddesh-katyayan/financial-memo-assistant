# AGENT_AUQUAN — Code walkthrough

This document walks through the **entire** implementation in execution order: what each file does, line-by-line logic where it matters, **why** it was built this way, and **what you could do instead**.

**Agent name:** `AGENT_AUQUAN` (constant in `agent_auquan/__init__.py`).

**What it does:** Reads any folder of `.txt` files, calls an LLM to extract facts per file, checks cross-file numeric conflicts, synthesizes an IC credit memo as JSON, and writes text + metadata to `--out-dir`.

---

## 1. End-to-end flow (one run)

```
starter.py
  → load .env
  → cli.main()
       → RunConfig from CLI args
       → run_pipeline()
            → PromptRegistry, LLMClient, LocalTxtDocumentStore
            → PipelineContext
            → PipelineOrchestrator.run()
                 1. ClarifyStage
                 2. IngestionStage
                 3. ExtractionStage   (N LLM calls, N = number of .txt files)
                 4. ConsistencyStage  (Python only)
                 5. AnalysisStage     (1–2 LLM calls)
                 6. RenderStage       (write files)
       → print paths to out/
```

**Outputs:** `output.json`, `memo.txt`, `run_meta.json`, `pipeline.log`.

---



## 2. Entry: `starter.py`

```python
load_env()                    # load project-root .env before anything else
from agent_auquan.cli import main
raise SystemExit(main())
```


| Why                                                                       | Alternative                                                                             |
| ------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `.env` must load **before** imports that might read `os.environ`.         | Call `load_dotenv` only inside `llm.py` (works but easy to forget for new entrypoints). |
| Thin wrapper keeps the case-study `starter.py` as the documented command. | `python -m agent_auquan.cli` only (no starter file).                                    |


---



## 3. Environment: `agent_auquan/env.py`

`load_env()`

1. Runs once (`_loaded` guard).
2. Tries `python-dotenv` → `load_dotenv(_PROJECT_ROOT / ".env")`.
3. `_PROJECT_ROOT` = parent of `agent_auquan/` (repo root).

If `dotenv` is not installed, it silently skips (API key must be exported manually).

`require_anthropic_api_key()`

1. Calls `load_env()`.
2. Returns `ANTHROPIC_API_KEY` or raises with a path hint to `.env`.


| Why                                             | Alternative                                       |
| ----------------------------------------------- | ------------------------------------------------- |
| Central place for secrets; never hardcode keys. | Pass `--api-key` on CLI (risky in shell history). |


---



## 4. CLI: `agent_auquan/cli.py`



### 4.1 `main()`

1. `load_env()` again (safe if `starter.py` was bypassed).
2. Argparse subcommand `run` with:
  - `--company` (required) — deal label for the whole run.
  - `--docs-dir` — folder of `*.txt`.
  - `--out-dir` — default `./out`.
  - `--model` — overrides default model in `llm.py`.
  - `--quiet` — turns off progress prints.
  - `--assume-defaults` — reserved for future interactive clarify (currently unused by stages).
3. Builds `RunConfig`, calls `run_pipeline(config)`, prints output paths.



### 4.2 `build_orchestrator(llm, prompts)`

Returns `PipelineOrchestrator` with **fixed stage list**:

```text
ClarifyStage → IngestionStage → ExtractionStage → ConsistencyStage → AnalysisStage → RenderStage
```

`ExtractionStage` and `AnalysisStage` receive the **same** `LLMClient` and `PromptRegistry` instances (shared call counter and token usage).


| Why                                                                    | Alternative                                                                              |
| ---------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Explicit ordered list — easy to read and reorder.                      | ReAct agent that picks tools dynamically (harder to test and predict).                   |
| No orchestrator retry on `AnalysisStage` anymore (repair is internal). | Retry whole stage on failure (doubled API calls; caused duplicate analyze/repair loops). |




### 4.3 `run_pipeline(config)`

1. `PromptRegistry()` — loads `prompts/manifest.yaml`.
2. `make_client(...)` — `LLMClient` with model, max output tokens, optional max call budget.
3. `LocalTxtDocumentStore(config.docs_dir)` — file access abstraction.
4. **Early exit** if `list_documents()` is empty (`SystemExit`).
5. `PipelineContext` with `config`, `store`, and `llm` attached (needed so `RenderStage` can write token stats).
6. Fills `metadata`: agent name, model id, prompt bundle id/version, per-prompt versions.
7. Appends initial `logs` lines (agent, company, docs path, model, prompt bundle).
8. `orchestrator.run(context)`.
9. Copies `llm.calls_made` / `llm.usage` into `context.metrics` (redundant with render reading `context.llm`, but useful if something reads context after run).


| Why                                                                              | Alternative                                                     |
| -------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| Fail fast on empty docs before any API spend.                                    | Let pipeline run and produce empty memo with `data_gaps`.       |
| `company_name` only from CLI, stored in `config` — never inferred from CIM text. | Let LLM set `company` from documents (breaks eval consistency). |


---



## 5. Configuration: `agent_auquan/config.py`

`RunConfig` dataclass:


| Field                 | Role                                                             |
| --------------------- | ---------------------------------------------------------------- |
| `company_name`        | Required; stripped empty → `ValueError` in `__post_init__`.      |
| `docs_dir`, `out_dir` | Coerced to `Path`.                                               |
| `max_chars_per_file`  | Default 80_000 — ingest truncation.                              |
| `model`               | Optional; else `MEMO_AGENT_MODEL` env, else `llm.DEFAULT_MODEL`. |
| `max_output_tokens`   | From `MEMO_AGENT_MAX_OUTPUT_TOKENS` env.                         |
| `max_llm_calls`       | Optional cap from `MEMO_AGENT_MAX_LLM_CALLS`.                    |
| `verbose`             | Progress prints in orchestrator / extraction / analysis.         |



| Why                                                                         | Alternative                  |
| --------------------------------------------------------------------------- | ---------------------------- |
| Single config object on `context.config` — stages don’t take 10 parameters. | Global settings module only. |


---



## 6. Shared state: `agent_auquan/context.py`

`PipelineContext` is the **only** object passed through every stage. Stages **mutate** it and return it.


| Field                                 | Who sets it                                   |
| ------------------------------------- | --------------------------------------------- |
| `config`, `document_store`, `llm`     | `run_pipeline`                                |
| `clarify_result`                      | ClarifyStage                                  |
| `documents`                           | IngestionStage                                |
| `document_extractions`, `extractions` | ExtractionStage                               |
| `inconsistencies`                     | ConsistencyStage                              |
| `report`, `rendered_memo`             | AnalysisStage, RenderStage                    |
| `metadata`                            | Many stages (errors, truncation, prompt info) |
| `metrics["stage_timings_ms"]`         | Orchestrator                                  |
| `logs`                                | Orchestrator + all stages                     |


`Document` — in-memory copy of one file after ingest (`filename`, `text`, `truncated` flag).

`ClarifyResult` — assumptions, warnings, file list, `ready` flag.


| Why                                                                                    | Alternative                                                               |
| -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| One bag of state — insert a new stage without changing function signatures everywhere. | Immutable context copies per stage (safer replay, more allocation).       |
| `llm` on context so render can record usage when writing `run_meta.json`.              | Pass `LLMClient` only into LLM stages (render had null usage bug before). |


---



## 7. Data contracts: `agent_auquan/schema.py`

Pydantic models mirror `schema_example.json` (IC memo product shape).

**Intermediate (extraction):**

- `MetricObservation` — `canonical_key`, `value` (string), `source_file`, quote, confidence.
- `Claim` — topic, text, source_file.
- `DocumentExtraction` — metrics + claims + `inconsistencies_raw` from **one** LLM call.
- `ExtractionResult` — merged result across documents.

**Final output:**

- `MemoReport` — `company`, `generated_at`, `assumptions`, nested `MemoSections` (business, leverage, ARR/NRR, risks, valuation, AI, `data_gaps`).

`Inconsistency` — deterministic cross-doc conflict (`canonical_key`, values, sources, message).

Uses `Optional[...]` and `List[...]` for **Python 3.9** compatibility with Pydantic.


| Why                                                                                                     | Alternative                                                          |
| ------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| Validate LLM JSON at boundaries — catch bad shapes early.                                               | Untyped `dict` until render (harder to debug).                       |
| Metric `value` as **string** — preserves “$18.0M” vs `18.2` wording from sources for consistency stage. | Parse all numbers to float in extract (loses formatting and nuance). |


---



## 8. Orchestrator: `agent_auquan/orchestrator.py`

`Stage` **protocol** — any class with `name: str` and `run(context) -> context`.

`PipelineOrchestrator.run`

For each stage:

1. If `verbose`, print `[AGENT_AUQUAN] StageName…`.
2. `_run_stage`:
  - Up to **2 attempts** only if stage name is in `retry_stages` (default **empty**).
  - Time the stage, store ms in `context.metrics["stage_timings_ms"]`.
  - Append `"StageName completed in Xms"` to `logs`.
  - On exception, log attempt failure; re-raise after last attempt.
3. If `verbose`, print done + timing.


| Why                                                                      | Alternative                                       |
| ------------------------------------------------------------------------ | ------------------------------------------------- |
| Cross-cutting timing/logging in one place.                               | Each stage prints and times itself (duplication). |
| Optional `retry_stages` for transient API errors only (not wired today). | Retry every stage on any error.                   |


---



## 9. Document access: `agent_auquan/document_store.py`

`LocalTxtDocumentStore`

- `list_documents()` — `root.glob("*.txt")`, sorted by filename (case-insensitive). **Non-recursive.** No required filenames.
- `read_document(doc_id)` — `doc_id` is filename; UTF-8 with `errors="replace"`; caches full text in `_cache`.
- `search(query)` — substring per line; for future targeted reads (unused in v1 pipeline).
- `metadata(doc_id)` — file size on disk.


| Why                                                                                       | Alternative                               |
| ----------------------------------------------------------------------------------------- | ----------------------------------------- |
| Stages don’t call `open()` directly — later you can add S3/PDF backend with same methods. | Read files inline in IngestionStage only. |
| Stable sort — reproducible runs and logs.                                                 | Random or filesystem order.               |


---



## 10. Prompts: `agent_auquan/prompts/`



### 10.1 `manifest.yaml`

- `bundle_id`, `bundle_version` — recorded in `run_meta.json`.
- Maps `prompt_id` → `default_version` → paths to `.md` files:
  - `extract_document`, `analyze`, `repair_json`
- `shared.analyst_brief` — text aligned with README analyst questions.



### 10.2 `registry.py` — `PromptRegistry`

- `render(prompt_id, **variables)` — loads system (+ optional user) templates, runs Python `str.format(**variables)`.
- Returns `RenderedPrompt` (`system`, `user`, `prompt_id`, `version`).
- `load_analyst_brief()` — shared markdown injected into analyze prompt.

Extract templates use `{company_name}`, `{source_file}`, `{document_text}`.

Analyze uses `{extractions_json}` (can be large), `{inconsistencies}`, etc.


| Why                                                                              | Alternative                         |
| -------------------------------------------------------------------------------- | ----------------------------------- |
| Prompts live in git, versioned (`v1/`, `v2/`) — change copy without code deploy. | Giant strings in `analysis.py`.     |
| `format()` is simple; no Jinja dependency.                                       | Jinja2 for conditionals in prompts. |


**Caveat:** `{` in prompt templates must be doubled (`{{`) for literal braces in JSON examples (see `extract_document/v1/system.md`).

---



## 11. LLM layer: `agent_auquan/llm.py`



### 11.1 `LLMClient` state

- `calls_made` — incremented per API call.
- `usage` — `input_tokens`, `output_tokens` summed from Anthropic response.
- `max_calls` — optional budget; raises if exceeded.



### 11.2 `complete_json(prompt)`

Used by **ExtractionStage** only.

1. Mock branch if `MEMO_AGENT_MOCK_LLM=1` → `_mock_response`.
2. Build Anthropic client with `require_anthropic_api_key()`.
3. `messages.create` with `system` + user message, `max_tokens` from map:
  - `extract_document`: 4096
  - `analyze` / `repair_json`: 8192
4. Collect text blocks → `_parse_json`:
  - Strip; error if empty.
  - Strip markdown ```json fences if present.
  - `json.loads`; on failure try `JSONDecoder.raw_decode` from first `{`.
  - Raise `LLMResponseError` with preview on failure.



### 11.3 `complete_pydantic(prompt, MemoReport)`

Used by **AnalysisStage** (analyze + repair).

1. Same budget/mock checks.
2. `model_type.model_json_schema()` as `input_schema` for tool `submit_memo_report`.
3. `tool_choice` forces that tool — model returns structured `tool_use` input.
4. `model_validate(block.input)`; fallback to text + `_parse_json` if no tool block.


| Why                                                                               | Alternative                                                             |
| --------------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| Tool use for final memo — fewer invalid JSON / Haiku empty replies.               | Only `complete_json` for everything (more parse errors).                |
| Per-document `complete_json` for extract — smaller prompts, attributable sources. | One giant prompt with all files (hits context limits, muddy citations). |
| Mock mode for CI/tests without API key.                                           | Record/replay HTTP fixtures only.                                       |




### 11.4 `make_client`

Resolves model: CLI → `MEMO_AGENT_MODEL` → `DEFAULT_MODEL` (`claude-sonnet-4-6`).

---



## 12. Merge logic: `agent_auquan/extraction_merge.py`

`merge_extractions(parts: list[DocumentExtraction])`

For each per-document extraction:

1. **Metrics** — append if `(canonical_key, value, source_file)` not seen.
2. **Claims** — dedupe by `(topic, text, source_file)`.
3. `inconsistencies_raw` — concatenate, dedupe order with `dict.fromkeys`.

Returns one `ExtractionResult`.


| Why                                                                        | Alternative                                          |
| -------------------------------------------------------------------------- | ---------------------------------------------------- |
| Pure Python merge — deterministic, testable without LLM.                   | Second LLM call to “merge extractions”.              |
| Keep **both** conflicting metric rows — ConsistencyStage detects conflict. | LLM picks one winner during merge (hides conflicts). |


---



## 13. Stages (logic in order)



### 13.1 `ClarifyStage` (`stages/clarify.py`)

1. `list_documents()` on store.
2. Default **assumption**: all `.txt` in folder are authoritative for `{company_name}`.
3. If no files → `ready=False`, warning, return (pipeline still continued if docs existed at CLI pre-check; this handles edge cases).
4. Warn on **zero-byte** files via `metadata().size_bytes`.
5. Set `clarify_result` with `files_discovered`, log file names.

**No LLM** in v1 clarify.


| Why                                        | Alternative                                          |
| ------------------------------------------ | ---------------------------------------------------- |
| Cheap gate + audit trail before API calls. | LLM asks up to 3 clarifying questions (interactive). |




### 13.2 `IngestionStage` (`stages/ingestion.py`)

For each document ref:

1. `read_document` full text.
2. `_truncate_text`: if len > `max_chars_per_file`, keep head + tail with `[... truncated ...]` marker.
3. Build `Document` list on context.
4. Set `metadata["truncated"]` if any file truncated; `files_ingested` list.


| Why                                                              | Alternative                                                  |
| ---------------------------------------------------------------- | ------------------------------------------------------------ |
| Head+tail keeps intro and recent tables in huge files.           | Truncate head only (lose footnotes/tables at end).           |
| v1: no sub-file chunking — one extract call per `Document.text`. | Chunk long files into many LLM calls (v2 in build flow doc). |




### 13.3 `ExtractionStage` (`stages/extraction.py`)

For each `context.documents` entry:

1. Optional verbose print `extraction i/N: filename`.
2. `prompts.render("extract_document", company_name, source_file, document_text)`.
3. `llm.complete_json(rendered)`.
4. `DocumentExtraction.model_validate(data)` → append to `parts`.

Then:

- `context.document_extractions = parts`
- `context.extractions = merge_extractions(parts)`
- Log metric/claim counts.


| Why                                                       | Alternative                                                      |
| --------------------------------------------------------- | ---------------------------------------------------------------- |
| **Forbidden by design:** one prompt containing all files. | Single-shot extract (simpler code, worse scale and attribution). |




### 13.4 `ConsistencyStage` (`stages/consistency.py`)

**No LLM.**

1. Group `extractions.metrics` by `canonical_key`.
2. For each key, normalize values (`lower`, strip commas).
3. If more than one distinct normalized value → append `Inconsistency` with all values/sources.
4. Append each `inconsistencies_raw` string as `canonical_key="note"`.


| Why                                                       | Alternative                                             |
| --------------------------------------------------------- | ------------------------------------------------------- |
| Generic — works for any deal, not Redwood-specific rules. | Hardcode “if ARR 18.0 vs 18.2” in Python.               |
| Separate stage — test conflicts without mocking LLM.      | Ask analyze LLM to notice conflicts only (misses some). |


**Limitation:** string compare only; “18.0” vs “18” may or may not match depending on normalization.

### 13.5 `AnalysisStage` (`stages/analysis.py`)

1. Build strings: clarify assumptions, inconsistency messages, full `extractions_json`.
2. Render `analyze` prompt with analyst brief from registry.
3. `_synthesize_report`:
  - Try `complete_pydantic` **→ MemoReport**.
  - On `LLMResponseError` or `ValidationError`, log and try `complete_json` fallback.
  - `_finalize_report`: force `company` from CLI, set `generated_at` if missing, `MemoReport.model_validate`.
  - Store `last_analyze_payload`, `last_validation_error`, `last_json_error` in metadata on failure.
4. If still `None`, render `repair_json` with validation errors + truncated previous JSON (12k chars max).
5. Run `_synthesize_report` again on repair prompt.
6. If still failing → `ValueError` with hint.
7. `report.model_copy(update={"company": company})` — **CLI company always wins**.


| Why                                                                                | Alternative                                                |
| ---------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| Two-step synthesize + repair — recover from schema mistakes without re-extracting. | Re-run full pipeline on validation error.                  |
| Force `company` after LLM — satisfies “company from args only” rule.               | Trust model’s company field.                               |
| Truncate repair payload — avoid empty model responses on huge JSON.                | Send full previous JSON (repair timeouts / empty replies). |




### 13.6 `RenderStage` (`stages/render.py`)

1. `render_memo_text(report)` — fixed section order, plain text for email/docs.
2. Write `output.json` — `report.model_dump_json(indent=2)`.
3. Write `memo.txt`.
4. Write `pipeline.log` — header timestamp + all `context.logs` lines.
5. Write `run_meta.json` — agent, company, model, prompt versions, timings, `llm_calls` **/** `llm_usage` **from** `context.llm`, truncation flag, files, logs array.


| Why                                                          | Alternative                                               |
| ------------------------------------------------------------ | --------------------------------------------------------- |
| Render is deterministic — no LLM cost, stable layout.        | LLM writes the memo prose only (JSON harder to validate). |
| JSON + text — UI can bind to schema; humans read `memo.txt`. | JSON only.                                                |


---



## 14. What each output file is


| File            | Source                                                    |
| --------------- | --------------------------------------------------------- |
| `output.json`   | Validated `MemoReport`                                    |
| `memo.txt`      | `render_memo_text()`                                      |
| `run_meta.json` | Run diagnostics (not the analyst deliverable)             |
| `pipeline.log`  | Same log lines as `run_meta.json["logs"]`, human-readable |


---



## 15. Tests and mock mode

`MEMO_AGENT_MOCK_LLM=1`

- `complete_json` / `complete_pydantic` return `_mock_response` without network.
- Extract mock returns one metric; analyze mock returns minimal valid `MemoReport` skeleton.

See `tests/test_agent_auquan.py` for merge, consistency, and mock E2E.


| Why                                 | Alternative                          |
| ----------------------------------- | ------------------------------------ |
| CI and local dev without API spend. | VCR cassettes of real API responses. |


---



## 16. Intentionally not in this codebase (yet)


| Feature                          | Where documented                            |
| -------------------------------- | ------------------------------------------- |
| Eval harness / golden cases      | `AGENT_BUILD_FLOW.md`                       |
| Sub-file chunking for huge docs  | v2 in build flow                            |
| ReAct tool loop                  | Optional in build flow                      |
| LLM clarify questions            | Clarify stage stub                          |
| `DocumentStore` S3/PDF backends  | Interface-ready, only local txt implemented |
| Parallel per-document extraction | Sequential loop (simpler; slower)           |


---



## 17. Mental model for extending the system

1. **New analyst section** → extend `schema.py` + `render_memo_text` + analyze prompt + `schema_example.json`.
2. **Better extraction** → edit `prompts/extract_document/v1/` and bump manifest version.
3. **New pipeline step** → implement `Stage`, insert in `build_orchestrator()` list, add fields to `PipelineContext` if needed.
4. **New document source** → new class with same methods as `LocalTxtDocumentStore`, pass into `PipelineContext`.

---



## 18. File index (quick reference)

```
starter.py                 → load .env, invoke cli.main
agent_auquan/
  __init__.py              → AGENT_NAME
  env.py                   → .env + API key
  cli.py                   → argparse, run_pipeline, orchestrator wiring
  config.py                → RunConfig
  context.py               → PipelineContext + Document + ClarifyResult
  schema.py                → Pydantic models
  orchestrator.py          → stage loop + timing
  document_store.py        → LocalTxtDocumentStore
  llm.py                   → Anthropic client, JSON + tool structured output
  extraction_merge.py      → merge per-doc extractions
  prompts/                 → manifest, registry, versioned .md templates
  stages/
    clarify.py
    ingestion.py
    extraction.py
    consistency.py
    analysis.py
    render.py
tests/test_agent_auquan.py
```

---

*This walkthrough matches the repository as of AGENT_AUQUAN v0.1. For architecture rationale and eval plans, see* `AGENT_BUILD_FLOW.md` *and* `TRADEOFFS.md`*.*