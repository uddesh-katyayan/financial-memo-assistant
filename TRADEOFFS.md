# AGENT_AUQUAN — tradeoffs

1. **Staged orchestrator** over a single script — easier to test and extend one stage at a time.
2. **Per-document LLM extract + Python merge** — no all-docs-in-one-prompt; no sub-file chunking in v1.
3. **`LocalTxtDocumentStore`** only — protocol-shaped API without extra backends yet.
4. **Versioned prompts on disk** — iteration without editing Python; `run_meta.json` records bundle version.
5. **Clarify is deterministic in v1** — file discovery and assumptions only; optional LLM clarify deferred.
6. **Consistency is generic** — groups extracted metrics by `canonical_key`, flags value mismatches across files.
7. **`company` from CLI** — forced onto `MemoReport` after analyze; not inferred from documents.
