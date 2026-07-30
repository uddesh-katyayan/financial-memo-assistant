# Credit Memo Agent — End-to-End Build Flow

This document is an **implementation spec for a coding agent**. Goal: ship a repeatable Python workflow in ~2 days with **pipeline first**, **evals second**.

**Important:** The repo’s `docs/` folder (CIM excerpt, banker call, financials) and **Project Redwood** narrative are **one example corpus only**. The agent must **not** assume specific filenames, companies, or numeric ground truth. Real **eval cases use different `.txt` sets, names, and content**; implementation and tests must be **deal-agnostic** except for the shared **analyst brief** and **output JSON schema**.

Read `README.md` (analyst request), `schema_example.json` (output contract), and treat Redwood `docs/` as a local smoke-test only.

---

## 0. Design principles (avoid overfitting)

| Layer | Fixed vs open |
|--------|----------------|
| **Analyst task** | Fixed — IC credit memo questions from versioned **`prompts/shared/analyst_brief/`** (aligned with `README.md`). |
| **Output shape** | Fixed — `schema_example.json` → Pydantic `MemoReport` (normalize `business_model` to a single object, not duplicate array entries). |
| **Input corpus** | **Open** — any set of `*.txt` files under `--docs-dir`; **no required filenames**. |
| **Company / deal label** | **CLI-provided** — required `--company` string; same value used for the full run (see §1.1). |
| **Deterministic logic** | **Generic** — operate on extracted `(metric_key, value, source_file, span)` tuples, not Redwood-specific constants. |
| **Eval expectations** | **Per-case** — each case ships its own `case.yaml` + optional `golden/<case>.json`; no shared “18.2 ARR” assertions in code. |

**Anti-patterns (do not implement):**

- Hardcoding `cim_excerpt.txt`, `banker_call.txt`, `financials.txt` as required inputs.
- Regex or rules that only fire on “Redwood”, “Greenfield”, or known dollar figures from the sample docs.
- Inferring or overriding **`company`** from document text when `--company` was passed on the CLI.
- Golden eval strings copied from the example deal in `consistency.py` or `pytest` (only in that case’s golden file, if at all).

---

## 1. Objectives and non-goals

### Objectives (ordered)

1. **End-to-end pipeline** runs on **any** `docs_dir` containing one or more `.txt` files and emits:
   - Valid **JSON** matching the memo schema.
   - **Human-readable text** (paste-friendly bullets).
2. **Clarify** records assumptions and **coverage gaps** relative to the analyst brief — not relative to a fixed file manifest.
3. **Inconsistency detection** is explicit in JSON (`data_inconsistencies`, `assumptions`, section-level flags), driven by **cross-source reconciliation**, not hand-tuned case facts.
4. **Easy iteration**: new requirements touch **versioned prompts + schema + renderer**, not deal-specific branches in `pipeline.py`.
5. **Test cases**: same CLI; different `--case` or `--docs-dir`; cases are **independent corpora** with their own golden config.
6. **Company name**: caller supplies **`--company`** at invocation; that exact string is the canonical deal label for the whole run (§1.1).

### 1.1 Company name (`--company`) — invocation contract

Every `run` (and eval harness that executes the pipeline) **must** receive a company name argument, e.g.:

```bash
python starter.py run \
  --company "Project Redwood" \
  --docs-dir ./docs \
  --out-dir ./out
```

**Rules:**

| Rule | Detail |
|------|--------|
| **Required** | CLI exits with clear error if `--company` is missing or blank. |
| **Single source of truth** | Value is stored on `context.config.company_name` (or `RunConfig.company_name`) at startup and **never re-derived** from docs in later stages. |
| **Output JSON** | `MemoReport.company` **must equal** `context.config.company_name` exactly (renderer and schema validation enforce this). |
| **LLM prompts** | Clarify, per-document extract, and analyze stages **include** the company name in the system or user prompt (“You are preparing an IC memo for **{company_name}**…”) so the model stays anchored; do **not** ask the model to pick a different display name. |
| **Mismatch in docs** | If sources use another legal name or codename, note it in `assumptions` or commentary — **do not** change `MemoReport.company`. |
| **Eval cases** | `case.yaml` may set `company:` for `run_evals.py`; that value is passed as `--company` when running the case. |

**Testing:** mock pipeline tests pass a fixed `company_name` in config; assert `output.json` `company` field matches.

### Non-goals for v1

- Production HTTP service, auth, or UI.
- Live web research (optional stub only).
- Perfect credit judgment — focus on **structure, citations, uncertainty, and inconsistency callouts**.

---

## 2. Architecture evaluation (four suggested changes)

| # | Suggestion | Verdict | Rationale |
|---|------------|---------|-----------|
| 1 | **Explicit `PipelineOrchestrator` + `Stage` protocol** | **Adopt in v1** (highest priority) | Low implementation cost; pays off immediately for logging, per-stage tests, inserting stages (e.g. consistency), and retrying one stage without rewiring `pipeline.py`. |
| 2 | **Single `PipelineContext`** | **Adopt in v1** | Natural companion to (1). Avoids growing parameter lists (`extract(docs)`, `analyze(extractions, clarify, …)`). Requirement changes add fields to context, not function signatures across the codebase. |
| 3 | **`DocumentStore` abstraction** | **Adopt interface in v1; one implementation** | Stages depend on `DocumentStore`, not `Path` + `open()`. v1: `LocalTxtDocumentStore` only. `search()` v1: cheap keyword / substring over indexed text (good enough for closed corpus). Defer PDF, S3, Drive, Notion to later backends implementing the same protocol. |
| 4 | **Per-unit extract → merge** (v1: **one document = one LLM call**; no sub-file chunking) | **Adopt merge in v1; defer chunking to v2** | v1 corpora are small `.txt` files (case study–scale). **Do not** split a single file into overlapping chunks yet. **Do** run one extraction per document, then merge/dedupe in Python—never one prompt with all docs pasted together. **v2+:** add `chunking.py` when `large_corpus` evals or `MAX_CHARS_PER_FILE` truncation requires reading a file in windows. |

**Not adopted as primary control flow:** open-ended **ReAct** for the full memo. Optional sub-loop may call `DocumentStore.read` / `search` inside **ExtractionStage** or a future **RetrievalStage** if evals require it.

---

## 3. Core runtime: orchestrator, context, document store

### 3.1 `PipelineOrchestrator`

The orchestrator owns the ordered stage list and cross-cutting behavior (timing, errors, optional per-stage retry).

```python
class Stage(Protocol):
    name: str

    def run(self, context: PipelineContext) -> PipelineContext: ...


class PipelineOrchestrator:
    def __init__(self, stages: list[Stage], *, retry_stages: set[str] | None = None): ...

    def run(self, context: PipelineContext) -> PipelineContext:
        for stage in self.stages:
            context = self._run_stage(stage, context)
        return context
```

**Default stage order:**

```
PipelineOrchestrator
  → ClarifyStage
  → IngestionStage        # uses DocumentStore
  → ExtractionStage       # v1: per-document LLM → merge (see §3.4)
  → ConsistencyStage      # deterministic; optional but recommended as its own stage
  → AnalysisStage
  → RenderStage
```

**Why a separate `ConsistencyStage`:** keeps `ExtractionStage` focused on recall from text; reconciliation stays testable without mocking the LLM.

**Orchestrator responsibilities:**

- Record `context.metrics.stage_timings_ms[stage.name]`.
- Append human-readable lines to `context.logs`.
- On failure: raise or set `context.metadata.error`; optional **retry once** for stages in `retry_stages` (typically `AnalysisStage` only).
- Support `orchestrator.run_from("ExtractionStage", context)` for debugging (re-run downstream only).

**CLI / `cli.py`:** parse **`--company`** (required), build `DocumentStore`, initial `PipelineContext` with `config.company_name`, stage list, and call `orchestrator.run()`.

### 3.2 `PipelineContext`

One mutable (or copy-on-write per stage if you prefer immutability) bag passed through every stage. Stages **read what they need and write their slice**; they do not call each other.

| Field | Set by | Purpose |
|--------|--------|---------|
| `config` | CLI / factory | `company_name` (**required**), `docs_uri`, `out_dir`, flags; analyst brief via **PromptRegistry** |
| `document_store` | factory | shared `DocumentStore` instance |
| `clarify_result` | ClarifyStage | assumptions, questions, warnings |
| `documents` | IngestionStage | `list[Document]` (id, path/uri, text, metadata) |
| `document_extractions` | ExtractionStage | raw per-document LLM outputs (v1) |
| `chunks` | ExtractionStage | **v2 only** — sub-file windows when a single doc exceeds budget |
| `chunk_extractions` | ExtractionStage | **v2 only** — raw per-chunk LLM outputs |
| `extractions` | ExtractionStage | merged `ExtractionResult` |
| `inconsistencies` | ConsistencyStage | reconciled conflicts |
| `report` | AnalysisStage | `MemoReport` (validated) |
| `rendered_memo` | RenderStage | final text |
| `metadata` | any | truncation, **`prompt_versions`**, files discovered |
| `metrics` | orchestrator / stages | timings, token counts per stage |
| `logs` | any | structured debug trail |

Use Pydantic or dataclasses for nested results (`ClarifyResult`, `ExtractionResult`, `MemoReport`); top-level `PipelineContext` can be a dataclass with optional fields defaulting to `None` until filled.

**Testing:** construct `PipelineContext` with fixture `documents` + mock LLM; run a **single** stage in isolation.

### 3.3 `DocumentStore`

Stages and tools depend on this protocol, not on filesystem details.

```python
class DocumentStore(Protocol):
    def list_documents(self) -> list[DocumentRef]: ...
    def read_document(self, doc_id: str, *, offset: int = 0, limit: int | None = None) -> str: ...
    def search(self, query: str, *, limit: int = 20) -> list[SearchHit]: ...
    def metadata(self, doc_id: str) -> DocumentMetadata: ...
```

**v1 implementation:** `LocalTxtDocumentStore(root: Path, glob="*.txt")`

- `list_documents`: stable sort by name.
- `read_document`: full file or window; enforces `MAX_CHARS` policy at ingest if desired.
- `search`: line or chunk-level substring / token match (no embeddings required for v1). Used for optional targeted re-read and future ReAct tools.
- `metadata`: size, mtime, `truncated`, mime=`text/plain`.

**Later backends (unchanged stages):** `S3DocumentStore`, `PdfDocumentStore` (extract text in adapter), etc.

**IngestionStage** calls `list_documents` + `read_document` and populates `context.documents`. v1: read each file whole (subject to `MAX_CHARS_PER_FILE` truncate + metadata flag if exceeded).

### 3.4 Extraction path (v1: per document → LLM → merge)

**v1 scope:** Each ingested **document** is one extraction unit. **No** `chunking.py`, no overlapping windows inside a file.

**Do not** implement a “dump all docs into one prompt” shortcut. **Do** implement:

```
Document (each entry in context.documents)
  → one LLM call with that file’s full text (v1)
  → DocumentExtraction (metrics, claims, citations)
  → Merge (Python): union metrics/claims across documents
  → Deduplicate: identical (canonical_key, value, source_file) collapsed
  → ExtractionResult on context
```

**Example (v1):** Three files → **three** LLM extraction calls → one merged `ExtractionResult`. If `financials.txt` and `call_notes.txt` both report ARR, **both** observations remain until **ConsistencyStage** reconciles conflicts.

**v1 limits:**

- Assume each `.txt` fits comfortably in the model context (case study: ~hundreds to low thousands of words per file).
- If a file exceeds `MAX_CHARS_PER_FILE`, **truncate at ingest** (head/tail), set `metadata.truncated`, and still extract from that truncated text—**do not** sub-chunk in v1.

**v2 (defer): sub-file chunking**

When evals include **large_corpus** (single huge file or many megabytes), add:

```
Document → Chunker (CHUNK_SIZE / OVERLAP) → LLM per chunk → merge → dedupe
```

Reuse the same `extraction_merge.py` and `ExtractionResult` shape; only the **unit of loop** changes (chunk vs document). Optional light LLM merge pass when chunk count exceeds a threshold.

| Phase | Corpus | Extraction unit |
|-------|--------|-----------------|
| **v1** | Small multi-file `.txt` sets | **One LLM call per document** |
| **v2** | One file > context or `large_corpus` case | **Chunk** within document (+ merge as today) |

**ConsistencyStage** runs **after** merge on `ExtractionResult` (+ optional regex on raw `context.documents`); feeds `context.inconsistencies` for **AnalysisStage**.

### 3.5 Optional ReAct (secondary)

Use only if per-document extract + `DocumentStore.search` evals fail on v2 corpora. ReAct tools should wrap **`DocumentStore`** (`read_document`, `search`), not raw paths. Termination unchanged: `submit_memo`, max steps, duplicate-tool guard, one JSON repair.

---

## 4. High-level diagram

```
                    PipelineOrchestrator
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                    ▼
   PipelineContext      DocumentStore         Stage.run(ctx)
   (single carrier)     (protocol)            loop + timings
```

```
ClarifyStage → IngestionStage → ExtractionStage → ConsistencyStage → AnalysisStage → RenderStage
                    │                  │
                    │                  └── v1: LLM × (one per doc) → Merge → ExtractionResult
                    └── list/read via DocumentStore
```

---

## 5. Repository layout (target)

```
project_redwood_agent/          # package name may match repo; logic must stay deal-agnostic
├── __init__.py
├── cli.py
├── orchestrator.py            # PipelineOrchestrator, Stage protocol
├── context.py                 # PipelineContext
├── stages/
│   ├── clarify.py             # ClarifyStage
│   ├── ingestion.py           # IngestionStage
│   ├── extraction.py          # ExtractionStage (v1: per-document loop)
│   ├── consistency.py         # ConsistencyStage
│   ├── analysis.py            # AnalysisStage
│   └── render.py              # RenderStage
├── document_store/
│   ├── protocol.py            # DocumentStore protocol + types
│   └── local_txt.py           # LocalTxtDocumentStore (v1 only)
├── extraction_merge.py        # merge + dedupe per-document (v2: per-chunk) outputs
├── chunking.py                # v2 only — sub-file Chunk when needed
├── schema.py
├── llm.py
├── tools.py                   # optional ReAct; uses DocumentStore
├── config.py                  # RunConfig, limits (no inline prompt bodies)
├── prompts/                   # all LLM prompt text — versioned (see §10.1)
│   ├── manifest.yaml          # prompt ids, versions, file paths
│   ├── registry.py            # load + render templates (company_name, etc.)
│   ├── clarify/
│   │   └── v1/
│   ├── extract_document/
│   │   └── v1/
│   ├── analyze/
│   │   └── v1/
│   └── repair_json/           # optional analyze repair pass
│       └── v1/
└── evals/
    ├── cases/
    │   └── <case_name>/       # names are arbitrary, not "redwood_*"
    │       ├── docs/          # any *.txt filenames
    │       └── case.yaml      # case metadata + eval hooks
    ├── golden/
    │   └── <case_name>.json   # per-case expectations only
    └── run_evals.py
tests/
├── test_orchestrator.py
├── test_context.py
├── test_document_store.py
├── test_extraction_merge.py
├── test_schema.py
├── test_consistency_stage.py
├── test_render.py
└── test_pipeline_mocked.py
starter.py
requirements.txt
TRADEOFFS.md
README_AGENT.md
```

Repo root `docs/` = **example smoke corpus** (Redwood). CI and evals should primary target `evals/cases/*`, not assume root `docs/` content.

Legacy note: logic may still live in flat modules (`clarify.py`, `extract.py`) during migration; **target shape** is `stages/` + `orchestrator.py` as above.

---

## 6. Stage-by-stage behavior (what each `Stage` does)

### ClarifyStage

**Reads:** `context.config` (including **`company_name`**), `context.document_store` (for `list_documents()` previews).

**Deterministic checks (no LLM):**

- Discover documents via **`document_store.list_documents()`** (v1: all `*.txt` under configured root).
- **Zero files** → `ready: false`, clear error; optional empty run with `data_gaps` only if `--allow-empty`.
- **Empty files** → warnings.
- **Do not** require specific filenames.

**Coverage heuristics (optional, generic):**

- Total byte count, file count.
- Optional keyword *categories* in brief (“financial”, “call notes”, “CIM”) — LLM or light classifier on **first N chars per file** to suggest “possible gap: no source looks like financial tables” — **heuristic only**, never block on filename.

**LLM (optional, 1 short call):**

- Input: file list + short preview per file.
- Prompt: “Given this IC memo brief, what material gaps remain?” Max **3** questions.
- `--assume-defaults`: no interactive questions; assumption e.g. “All `.txt` files in docs_dir treated as authoritative for **{company_name}**; no external data.”

**Writes:** `context.clarify_result` (`ready`, `assumptions`, `questions`, `warnings`, `files_discovered`).

**Do not block** unless `--strict` or zero files.

---

### IngestionStage

- Uses `context.document_store.list_documents()` and `read_document()`.
- Builds `context.documents` with full text; if over `MAX_CHARS_PER_FILE`, truncate (head/tail), flag `metadata.truncated`. **v1 does not split one file into chunks.**

---

### ExtractionStage

**Goal:** Citable facts in `ExtractionResult`, **deal-agnostic**, via **per-document** extraction in v1 (§3.4).

**v1 loop:** for each `context.documents` entry → LLM → `DocumentExtraction`. Prompt includes **`context.config.company_name`** (memo subject; extract facts about this deal from this file only).

Per-document LLM output schema (subset):

- `metrics: list[MetricObservation]` — `canonical_key` from controlled vocabulary in prompt; `unknown` bucket when needed.
- `claims: list[{topic, text, source_file}]`.
- `inconsistencies_raw` (optional per document).

After all documents: `extraction_merge.py` → `context.extractions`; store raw outputs in `context.document_extractions` for debugging.

**Forbidden in v1:** one LLM call with **all** files concatenated. **Not required in v1:** sub-file chunking (`chunking.py`).

---

### ConsistencyStage

- Input: `context.extractions`, optionally raw `context.documents`.
- Parse numbers from observations; group by `canonical_key`; emit `context.inconsistencies`.
- Optional safe math (leverage, implied multiples) with config tolerances.
- **No** deal-specific constants.

---

### AnalysisStage

**Inputs:**

- Analyst brief text from **`PromptRegistry`** (`shared/analyst_brief`, §10.1), synced with `README.md` quote.
- `context.extractions`, `context.clarify_result`, `context.inconsistencies`.
- JSON schema for `MemoReport`.

**System prompt rules:**

- Answer every bullet in the brief using **only** provided extractions; `data_gaps` for missing material.
- `company` field: **set to `context.config.company_name`** — required, no inference from documents.
- `ai_differentiation.verdict` ∈ `{real, marketing, mixed}`.
- `risks`: 3–5 with `mitigation`.
- Uncertain numbers: best estimate + uncertainty called out.
- Surface cross-doc conflicts in `sections.*.data_inconsistencies` / top-level `assumptions` as appropriate.

**Validation:** Pydantic + one repair LLM call on failure.

---

### RenderStage

- Pure Python from `context.report` → `context.rendered_memo`.
- Section order follows **schema / brief**, not example doc order.
- Lead with **Assumptions** and **Data inconsistencies**.
- Memo title/header uses **`context.config.company_name`** (same as JSON `company`).
- Write `output.json`, `memo.txt`, optional `run_meta.json` (prompt version, files read, truncation).

---

## 7. Tooling decision matrix

Closed corpus credit memo; comps and facts must come from provided `.txt` unless web is explicitly enabled later.

| Tool | v1 | Verdict |
|------|-----|---------|
| **Document reader** | Yes | Core — implement via **`DocumentStore`** (`list`, `read`, `search`, `metadata`) |
| **Shell** | No | Skip by default (optional `--allow-shell`) |
| **Web search** | No | Stub; prompt: use corpus only |
| **Code / math** | Partial | Fixed functions in `consistency.py` / `compute_metrics.py`, not arbitrary `exec()` |

ReAct tools (if any): `read_document`, `submit_memo`. Add `search_documents(query)` only after large-corpus eval failures.

---

## 8. Multi test-case design (generic)

### Case = directory + config

```
evals/cases/<case_name>/
├── docs/
│   └── *.txt              # any names, any fictional deal
└── case.yaml
```

**Example `case.yaml` (per case, not global):**

```yaml
description: "Cross-doc ARR conflict"
company: "Acme Corp"          # passed to pipeline as --company
docs_glob: "*.txt"
expect:
  min_files: 1
  schema_valid: true
  risks_count: [3, 5]
golden: golden/<case_name>.json   # optional
```

**CLI:**

```bash
python starter.py run \
  --company "Acme Corp" \
  --docs-dir evals/cases/<case_name>/docs \
  --out-dir /tmp/out
python starter.py run --case <case_name>   # resolves docs + company from case.yaml
```

### Case **archetypes** (implement these behaviors; names are yours)

| Archetype | What varies | What eval checks |
|-----------|-------------|------------------|
| **baseline** | Coherent small corpus | Valid schema, memo non-empty, cites multiple files |
| **cross_doc_conflict** | Two sources disagree on a numeric field | Output mentions inconsistency; consistency layer fires |
| **sparse_corpus** | Minimal or one file | Rich `data_gaps`, assumptions; no hallucinated depth |
| **large_corpus** | Padding or many files | v1: truncate + per-doc extract; v2: enable chunking when this archetype is required |

Do **not** bake archetype names or Redwood content into production code — only into `evals/cases/*` fixtures.

**Redwood `docs/`:** optional `evals/cases/example_redwood/` for demo parity with the case study writeup; **not** the canonical test suite if your real cases differ.

---

## 9. Evals (design now, implement after pipeline)

### Layer A — Deterministic (CI, no API key)

- Schema validation for all fixture outputs (mock LLM).
- `LocalTxtDocumentStore`: arbitrary filenames; `IngestionStage` populates context.
- `extraction_merge.py`: two per-document fixtures → single deduped `ExtractionResult`.
- Per-stage unit tests: `ExtractionStage.run(context)` with mock LLM returning fixed per-document JSON.
- `consistency.py`: **synthetic** two-snippet fixtures with conflicting numbers → inconsistency emitted.
- Render smoke tests; output `company` equals configured `company_name`.
- Per-case `case.yaml` checks: `min_files`, enum fields, `risks` length bounds, optional `company` matches JSON.

### Layer B — Per-case golden (needs API key)

`golden/<case_name>.json` example shape:

```json
{
  "must_include_strings": [],
  "must_include_any": [["leverage", "debt"], ["ARR", "recurring"]],
  "must_not_include": ["placeholder TBD only"],
  "field_checks": {
    "sections.ai_differentiation.verdict": ["real", "marketing", "mixed"]
  },
  "numeric_tolerance": []
}
```

- **`must_include_strings`**: only strings **true for that case’s docs**, maintained in golden files — never in Python constants.
- **`numeric_tolerance`**: optional per-case bounds on schema numeric fields when ground truth is known for that fixture.

### Layer C — LLM-as-judge (optional)

- Rubric tied to **ANALYST_BRIEF** coverage, citation discipline, hallucination — case-agnostic prompt.

### Running

```bash
pytest tests/
python -m project_redwood_agent.evals.run_evals --cases all --out evals/results/
```

Log model id, **`prompt_bundle_id`** / per-prompt versions (§10.1), latency, tokens per case.

### Improving from evals

1. Tune per-document extract prompt and merge rules before adding ReAct.
2. Tune controlled metric vocabulary in extract prompt.
3. Add `chunking.py` + sub-file extract when `large_corpus` evals require it; then `DocumentStore.search` / ReAct if still failing.

---

## 10. LLM integration

- `anthropic` SDK; `ANTHROPIC_API_KEY` from env.
- `MEMO_AGENT_MODEL` (or similar) — avoid deal-named env vars.
- Retries, redacted logging, `MEMO_AGENT_MOCK_LLM=1` for tests.
- Stages call **`PromptRegistry`** (§10.1); **no** long prompt strings embedded in stage modules.

### 10.1 Prompt versioning (required for v1)

**Goal:** Every LLM call uses **named, versioned** prompt assets so you can improve copy, rubrics, and JSON instructions later without guessing which run used which text.

**Rules:**

| Rule | Detail |
|------|--------|
| **No inline prompts** | Do not hardcode multi-line system/user prompts in `stages/*.py` or `llm.py`. Load from `prompts/`. |
| **One directory per prompt id** | e.g. `clarify`, `extract_document`, `analyze`, `repair_json` (and `llm_judge` if Layer C). |
| **Version folders** | `prompts/<prompt_id>/v1/system.md`, `user.md` (or single `prompt.md` if no split). New iteration → add `v2/`, switch default in manifest. |
| **Manifest** | `prompts/manifest.yaml` maps `prompt_id` → `default_version` → relative file paths. Optional `description` + `changelog` per version. |
| **Stable ids** | `prompt_id` never renames; only version folders grow. |
| **Template variables** | `PromptRegistry.render(prompt_id, variables)` — e.g. `company_name`, `analyst_brief`, `document_text`, `extraction_json`. Variables documented in manifest or a one-line comment at top of each `.md` file. |
| **ANALYST_BRIEF** | Lives as versioned content too — e.g. `prompts/shared/analyst_brief/v1.md` — injected into analyze (and clarify if needed), not duplicated in `config.py`. |

**Example `manifest.yaml` (illustrative):**

```yaml
bundle_id: memo-agent-prompts
bundle_version: "1.0.0"   # bump when any default prompt version changes

prompts:
  clarify:
    default_version: v1
    versions:
      v1:
        system: clarify/v1/system.md
  extract_document:
    default_version: v1
    versions:
      v1:
        system: extract_document/v1/system.md
        user: extract_document/v1/user.md
  analyze:
    default_version: v1
    versions:
      v1:
        system: analyze/v1/system.md
        user: analyze/v1/user.md
  repair_json:
    default_version: v1
    versions:
      v1:
        system: repair_json/v1/system.md

shared:
  analyst_brief:
    default_version: v1
    versions:
      v1: shared/analyst_brief/v1.md
```

**`PromptRegistry` API (implement in `prompts/registry.py`):**

```python
class PromptRegistry:
    def __init__(self, manifest_path: Path | None = None): ...

    def bundle_id(self) -> str: ...
    def bundle_version(self) -> str: ...
    def resolved_versions(self) -> dict[str, str]: ...  # prompt_id -> "v1"

    def render(self, prompt_id: str, *, version: str | None = None, **variables) -> RenderedPrompt:
        """Returns system/user strings for the LLM call."""
```

- CLI flag **`--prompt-version-override`** (optional, advanced): `extract_document=v2` for A/B without editing manifest.
- Tests: load manifest in CI; assert all referenced files exist; snapshot-test `render()` with fixture variables (no API).

**Record versions on every run:**

1. At pipeline start, attach to `context.metadata`:
   - `prompt_bundle_id`, `prompt_bundle_version`
   - `prompt_versions: { "clarify": "v1", "extract_document": "v1", ... }`
2. Write **`run_meta.json`** beside outputs (with `model`, timings, `company_name`, truncation flags):

```json
{
  "company_name": "Project Redwood",
  "model": "claude-sonnet-4-...",
  "prompt_bundle_id": "memo-agent-prompts",
  "prompt_bundle_version": "1.0.0",
  "prompt_versions": {
    "clarify": "v1",
    "extract_document": "v1",
    "analyze": "v1",
    "repair_json": "v1"
  }
}
```

**When improving prompts:**

1. Copy `v1/` → `v2/` for the prompt id that changes; edit `v2` files.
2. Point `default_version` to `v2` in manifest (or use override flag to test).
3. Bump **`bundle_version`** (semver patch/minor) whenever the default set changes.
4. Re-run evals; compare `run_meta.json` + scores across `bundle_version` values.

**Stages → prompt ids (v1):**

| Stage | LLM call | `prompt_id` |
|-------|----------|-------------|
| ClarifyStage | optional gap questions | `clarify` |
| ExtractionStage | per document | `extract_document` |
| AnalysisStage | memo JSON | `analyze` |
| AnalysisStage | validation repair | `repair_json` |

ConsistencyStage and RenderStage: **no** LLM prompts in v1.

---

## 11. Schema alignment

- `schema_example.json` defines the **IC memo product**; it is not tied to Redwood field values.
- Normalize `business_model` to one object in code.
- Pydantic v2; optional fields appended for forward compatibility.
- **`company`**: top-level string on `MemoReport`; **AnalysisStage** (or a final normalize step before validate) sets it from `context.config.company_name` so the LLM cannot drift.

---

## 12. Iteration without breaking v1

Mid-session requirement changes (new section, new constraint):

1. Bump **`prompt_bundle_version`** and/or the **`default_version`** for the affected `prompt_id` (§10.1).
2. Extend schema + renderer section map.
3. Add case-specific golden entries for affected eval cases only.
4. Default new fields so **old cases** still validate.

No `if company == "Redwood"` in pipeline code.

**Requirement changes with orchestrator + context:**

- New stage (e.g. “ComplianceStage”): implement `Stage`, insert in orchestrator list, add optional fields on `PipelineContext`.
- New data source: new `DocumentStore` backend; stages unchanged.

---

## 13. Two-day schedule (suggested)

### Day 1 — Pipeline

| Block | Deliverable |
|-------|-------------|
| Morning | `context.py`, `orchestrator.py`, `document_store/`, `prompts/` + `registry.py`, `schema.py`, `llm.py` + mock |
| Midday | `stages/extraction.py` + `extraction_merge.py`, `stages/consistency.py` |
| Afternoon | `stages/analysis.py`, `stages/render.py`, `stages/clarify.py`, `stages/ingestion.py`, `cli.py`, `starter.py` |
| Evening | One **non-Redwood** fixture case + per-stage pytest; `TRADEOFFS.md` draft |

**Exit:** `run --company "…" --docs-dir <any-case-docs>` → valid JSON + memo with matching `company` field.

### Day 2 — Evals and hardening

| Block | Deliverable |
|-------|-------------|
| Morning | All archetype cases under `evals/cases/` (your real corpora) |
| Midday | `run_evals.py` Layer A + B |
| Afternoon | v2 chunking only if needed; requirement-change demo |
| Buffer | `README_AGENT.md`; optional `example_redwood` case for README parity |

---

## 14. Coding agent execution order

1. `requirements.txt`
2. `prompts/manifest.yaml` + `prompts/registry.py` + initial **v1** prompt files for clarify / extract / analyze / repair
3. `config.py` — `RunConfig` with **required `company_name`**, `MAX_CHARS_PER_FILE`
4. `context.py` — `PipelineContext` fields (§3.2)
5. `orchestrator.py` — `Stage` protocol, timings, optional retry
6. `document_store/protocol.py` + `local_txt.py`
7. `schema.py` (fix `business_model` shape)
8. `llm.py` + mock — accepts `RenderedPrompt` from registry
9. `extraction_merge.py` (skip `chunking.py` in v1)
10. `stages/*` — load prompts via registry only
11. Wire default stage list in `cli.py` (**require `--company`**); `starter.py` delegates
12. E2E on **at least one non-example** case directory; verify `run_meta.json` prompt fields
13. `evals/cases/*` + `golden/*` + `run_evals.py` (log `prompt_bundle_version`)
14. `tests/*` — manifest file existence, registry render, orchestrator isolation
15. `TRADEOFFS.md`, `README_AGENT.md`

---

## 15. Tradeoffs (`TRADEOFFS.md`)

1. Orchestrator + context vs monolithic `pipeline.py` — small upfront cost, large iteration win.
2. `DocumentStore` interface vs direct file I/O — one local backend now; backends later without stage changes.
3. Versioned **prompt bundle** (`prompts/` + manifest) vs inline strings — reproducible evals and safe iteration.
4. v1 **per-document** extract + merge vs v2 sub-file chunking — simpler v1; chunk when `large_corpus` demands it.
5. Separate `ConsistencyStage` vs folding into extract — clearer tests and prompts.
6. Staged pipeline vs full ReAct — reliability vs flexibility.
7. No web search — corpus-bound facts.
8. Non-blocking clarify — automation-friendly.
9. Fixed memo schema vs open inputs — product consistency across deals.

---

## 16. Success checklist

- [ ] **`--company` is required**; `MemoReport.company` and memo header match `config.company_name` for the full run.
- [ ] `PipelineOrchestrator` runs ordered stages; timings in `context.metrics`.
- [ ] All stages use **`PipelineContext`** only (no cross-stage ad hoc parameters).
- [ ] Ingestion uses **`DocumentStore`**; no stage opens `docs_dir` directly.
- [ ] Extraction uses **one LLM call per document** + merge (v1); **no** all-docs-in-one-prompt; **no** sub-file chunking in v1.
- [ ] `run` works with **arbitrary** `*.txt` set (different names per case).
- [ ] No required-filename allowlist in production code.
- [ ] `ConsistencyStage` tests use synthetic conflicts, not repo `docs/` literals.
- [ ] All LLM stages use **`PromptRegistry`**; `run_meta.json` records `prompt_bundle_version` + per-id versions.
- [ ] No multi-line prompt strings in `stages/*.py` (only in `prompts/`).
- [ ] Output validates; memo addresses **analyst brief** bullets (versioned under `prompts/shared/analyst_brief/`).
- [ ] ≥3 eval case archetypes under `evals/cases/` (your corpora, not necessarily Redwood).
- [ ] `pytest` passes without API key.
- [ ] With API key, `run_evals` passes per-case goldens.
- [ ] Schema/prompt change does not require editing deal-specific code.

---

## 17. Reference: analyst brief

Versioned file **`prompts/shared/analyst_brief/v1.md`**, kept in sync with the analyst quote in `README.md`. Loaded through **`PromptRegistry`** and passed into analyze (and clarify if needed) as a template variable. **Brief defines the product; docs define the evidence.** When the brief changes, bump analyst_brief to **v2** and `bundle_version` (§10.1).

---

*End of build flow. Implement §3–6 (orchestrator, context, store, stages) and §14 first; §9 evals second. Treat repo `docs/` as optional example material only.*
