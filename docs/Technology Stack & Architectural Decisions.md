## 3. Chosen Technology Stack & Rationale

*(Update the exact tool/model names below to match what you have installed in `requirements.txt` and `.env.example`)*

* **Backend & API Framework:** **FastAPI (Python)** — Fast request/response validation with Pydantic, clean file-upload handling (`UploadFile`), and native async support for multi-agent orchestration.
* **Data Validation & Schemas:** **Pydantic v2** — Enforces strict structured JSON schemas across bug submissions, historical defects, `bug_context`, and all five agent outputs.
* **LLM (Agent Reasoning):** **[e.g., Gemini 2.5 Flash / GPT-4o-mini / Llama-3 via Ollama]** — Strong structured JSON output adherence and reasoning capability for triage, log extraction, root cause hypotheses, and remediation.
* **Embedding Model:** **[e.g., `text-embedding-004` / `all-MiniLM-L6-v2` / `BAAI/bge-base-en-v1.5`]** — Produces consistent semantic vectors across bug descriptions, stack traces, and resolutions; pinned to a single model/version to prevent vector space drift.
* **Vector Database:** **[e.g., ChromaDB / FAISS / Qdrant]** — Lightweight local/embedded setup with metadata filtering (`ecosystem`, `component`, `chunk_type`, `resolution_status`) for fast semantic retrieval.
* **Submission & Metadata Database:** **[e.g., SQLite / PostgreSQL]** — Reliable relational persistence for submitted bug reports, uploaded file references, diagnosis results, and lifecycle status tracking.
* **Frontend:** **[e.g., React / Next.js / Streamlit]** — Clean interface for bug submission, file upload, and structured diagnosis display.


## 3. Chosen Technology Stack & Rationale

* **API & Web Server:** **FastAPI + Uvicorn + python-multipart** — Provides typed request/response validation, clean multipart file uploads for log/report files, and lightweight local/server execution.
* **Schemas & Validation:** **Pydantic** — Enforces structured contracts across bug reports, historical defects, orchestrator state (`bug_context`), and all five agent outputs[cite: 4, 5, 6].
* **Relational Database ORM:** **SQLAlchemy** — Manages bug submission records, uploaded file references, lifecycle states, and diagnosis outputs with easy switching between SQLite and PostgreSQL.
* **Vector Store:** **ChromaDB** — Supports persistent local vector indexing and metadata filtering (`ecosystem`, `component`, `chunk_type`, `resolution_status`) for RAG retrieval and duplicate matching[cite: 4, 5, 6].
* **Embeddings:** **SentenceTransformers (`sentence-transformers`)** — Runs semantic embedding generation locally with a pinned model and dimension so KB chunks and query/duplicate embeddings stay consistent[cite: 4].
* **Dataset Processing:** **Pandas** — Handles tabular/JSON bug dataset loading, field normalization, deduplication/filtering, and analytics summaries[cite: 4, 5].
* **Frontend Interface:** **Streamlit** — Enables rapid development of the Bug Submission view, Structured Findings Display, KB growth controls, and pattern analytics[cite: 4, 5, 6].
* **Environment & HTTP Client:** **python-dotenv + requests** — Manages environment configuration from `.env` and communicates with LLM/external services.
* **LLM (Agent Reasoning):** **[Specify exact model & provider, e.g., Gemini / OpenAI / local model]** — Selected for structured JSON output reliability and multi-step reasoning across triage, log parsing, root cause, and remediation[cite: 4, 6].