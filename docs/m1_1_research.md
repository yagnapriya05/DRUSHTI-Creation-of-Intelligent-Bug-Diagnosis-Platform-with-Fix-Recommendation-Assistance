# M1.1 — Research & Technical Understanding

## 1. Software Defect Analysis Workflow & RAG Integration

### End-to-End Defect Analysis Stages
1. **Intake & Validation:** Receive bug summary, description, stack traces, error logs, and uploaded files; validate formats and redact sensitive tokens/credentials.
2. **Triage:** Classify severity (`Critical`, `High`, `Medium`, `Low`), assign priority, and identify the affected component.
3. **Log & Stack Trace Analysis:** Extract exception type, core error message, exact failure point (file, class, method, line), and execution code path.
4. **Duplicate & Related Defect Detection:** Compare the incoming bug against historical defects and prior submissions to detect duplicates or related issues before duplicating engineering work.
5. **Root Cause Analysis:** Combine triage and log signals with retrieved historical defects to form ranked root cause hypotheses with confidence scores.
6. **Remediation Recommendation:** Generate grounded fix steps and verification checks based on historical resolutions and code/log context.
7. **Resolution & Knowledge Base Growth:** Once a bug is resolved with a confirmed fix, validate and index it back into the vector store for future diagnoses.

### How Semantic Similarity, Embeddings & RAG Fit In
* **Embeddings & Semantic Similarity:** Dense vector embeddings map bug text and error patterns into a continuous vector space. Using cosine similarity, the platform finds conceptually matching defects even when engineers describe the same failure with different wording.
* **Why RAG Over Pure LLM Generation:** Asking an LLM alone to diagnose bugs risks hallucinated fixes and unverified root causes. Retrieval-Augmented Generation (RAG) grounds reasoning in real historical defects—retrieving relevant `description`, `stack_trace`, `comment`, and `resolution` chunks so agents can cite concrete prior cases and explicitly flag `Insufficient Evidence` when matches are weak.
* **Embedding Consistency Rule:** Incoming bug queries must use the exact same embedding model, version, and text normalization rules used when indexing the Historical Defect Knowledge Base.

---

## 2. Historical Bug Dataset Quirks (Mozilla, Apache, Eclipse)

Analyzing public bug trackers across **Mozilla (Bugzilla)**, **Apache (Jira/Bugzilla)**, and **Eclipse (Bugzilla)** reveals several structural differences that our ingestion pipeline must standardize:

* **Component & Product Hierarchies:**
  * Mozilla and Eclipse pair a top-level `Product` with a `Component`, while Apache projects use project keys plus multi-value `components` or labels.
  * *Decision:* Store `ecosystem` (`mozilla`, `apache`, `eclipse`) and normalize the primary `component` string in metadata while preserving raw component labels for reference.
* **Status vs. Resolution Semantics:**
  * A ticket marked `RESOLVED` or `CLOSED` is not necessarily fixed—resolutions include `FIXED`, `DUPLICATE`, `INVALID`, `WONTFIX`, and `WORKSFORME`.
  * *Decision:* Track both `status` and `resolution_status`. Prioritize `FIXED` defects when recommending resolutions, and avoid treating `INVALID`/`WONTFIX` tickets as valid fix patterns.
* **Unstructured Stack Traces & Logs:**
  * Stack traces are frequently pasted inline inside descriptions or buried in long comment threads alongside timestamps, HTML entities, and quoted replies.
  * *Decision:* Clean markup/noise during ingestion and separate content into typed chunks (`description`, `stack_trace`, `comment`, `resolution`) so retrieval can filter or boost specific chunk types.
* **Varying Signal Quality:**
  * Some reports contain full JVM/Python/C++ stack traces and clear commit notes, while others contain only a brief symptom summary.
  * *Decision:* Design downstream agents to handle partial/description-only inputs gracefully and lower confidence scores when logs or historical matches are sparse.

---

## 3. Chosen Technology Stack & Rationale

*(Update the exact tool/model names below to match what you have installed in `requirements.txt` and `.env.example`)*

* **Backend & API Framework:** **FastAPI (Python)** — Fast request/response validation with Pydantic, clean file-upload handling (`UploadFile`), and native async support for multi-agent orchestration.
* **Data Validation & Schemas:** **Pydantic v2** — Enforces strict structured JSON schemas across bug submissions, historical defects, `bug_context`, and all five agent outputs.
* **LLM (Agent Reasoning):** **[e.g., Gemini 2.5 Flash / GPT-4o-mini / Llama-3 via Ollama]** — Strong structured JSON output adherence and reasoning capability for triage, log extraction, root cause hypotheses, and remediation.
* **Embedding Model:** **[e.g., `text-embedding-004` / `all-MiniLM-L6-v2` / `BAAI/bge-base-en-v1.5`]** — Produces consistent semantic vectors across bug descriptions, stack traces, and resolutions; pinned to a single model/version to prevent vector space drift.
* **Vector Database:** **[e.g., ChromaDB / FAISS / Qdrant]** — Lightweight local/embedded setup with metadata filtering (`ecosystem`, `component`, `chunk_type`, `resolution_status`) for fast semantic retrieval.
* **Submission & Metadata Database:** **[e.g., SQLite / PostgreSQL]** — Reliable relational persistence for submitted bug reports, uploaded file references, diagnosis results, and lifecycle status tracking.
* **Frontend:** **[e.g., React / Next.js / Streamlit]** — Clean interface for bug submission, file upload, and structured diagnosis display.

---

## 4. Key Risks & Mitigations

* **Embedding Drift:** Changing embedding models mid-project invalidates stored vectors. *Mitigation:* Pin the embedding model name and vector dimension in configuration (`.env`) and tag indexed chunks with `embedding_model`.
* **Noisy Historical Data:** Duplicate or unverified bugs polluting fix recommendations. *Mitigation:* Filter by `resolution_status` during retrieval and enforce an approval gate before newly resolved bugs enter the KB.
* **Weak Evidence Hallucination:** Agents guessing root causes when no similar defect exists. *Mitigation:* Separate retrieved evidence from agent reasoning in output schemas and return `insufficient_evidence` below similarity/evidence thresholds.