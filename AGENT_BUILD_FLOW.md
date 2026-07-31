# Credit Memo Agent - Design

## Goal

Build an agent that reads a set of company documents and generates a structured credit memo.

The system should also evaluate the quality of the generated memo.

---

# High Level Pipeline

The agent will run in the following stages:

### 1. Clarify
- Validate inputs.
- Check whether all required documents are available.
- Record assumptions if some information is missing.

---

### 2. Ingestion
- Read all documents from the input directory.
- Store document text in a common format for later stages.

---

### 3. Extraction
- Process each document independently.
- Extract important facts such as metrics, business details, financials, risks, etc.
- Merge all extracted information into a common structure.

---

### 4. Consistency
- Compare extracted information across documents.
- Identify conflicting values (for example different ARR or EBITDA numbers).
- Store inconsistencies for the final report.

---

### 5. Analysis
- Use the extracted information to generate the final credit memo.
- Populate the output schema.
- Mention assumptions and data gaps wherever required.

---

### 6. Rendering
- Convert the structured output into:
    - JSON
    - Human-readable memo

---

### 6. Export
- Outputs different formats like 
  - html
  - pdf

---

# Schemas

Some common schemas will be required throughout the pipeline.

- **Document** - stores document text and metadata.
- **ExtractionResult** - stores facts extracted from individual documents.
- **Inconsistency** - stores conflicting information detected during reconciliation.
- **MemoReport** - final structured credit memo.
- **PipelineContext** - shared object passed between pipeline stages.

---

# Evaluations

Initially we will build three evaluations.

### 1. Completedness (Deterministic)

Checks whether every required field in the memo has been generated.

Examples:
- Required sections present
- Mandatory fields populated
- Valid output schema

---

### 2. Correctness (Deterministic)

Checks whether values in the memo match the extracted data.

Examples:
- Financial numbers
- Company details
- Risk sections
- Facts copied correctly

---

### 3. Groundedness (LLM-as-a-Judge)

Uses an LLM to verify whether every statement in the generated memo is supported by the provided documents.

The judge will receive:
- Source documents
- Generated memo

The output will indicate whether unsupported or hallucinated information exists.

---

# Notes

- Keep every stage independent.
- Each stage should have a well-defined input and output.
- The pipeline should work for any company and should not depend on specific document names.
- Additional evaluation metrics can be added later without changing the pipeline.