```mermaid
flowchart TB
    subgraph M1_SUB["M1: Submission & Storage"]
        UI["Bug Submission / UI"]
        API["Backend / API Layer"]
        PROC["Bug Report Processing Module"]
        STORE[("Bug Report Upload & Storage")]
        SUB_DB[("Bug Report / Submission DB")]
    end

    subgraph M1_KB["M1: Historical Defect Knowledge Base & RAG"]
        KB_RAW[("Historical Defect KB\n(Mozilla, Apache, Eclipse)")]
        CLEAN["Data Cleaning & Chunking Pipeline"]
        EMB["Embedding Generation Module"]
        VEC_DB[("Vector Database / Semantic Search")]
        RAG["RAG Retrieval Pipeline"]
        KB_UPD["Knowledge Base Update Module\n(Future / Incremental)"]
    end

    subgraph FUTURE_AGENTS["Future Milestones: LLM & AI Agent Layer (Designed Now)"]
        LLM["LLM Backend"]
        ORCH["Agent Orchestrator"]
        A_TRI["Triage Agent"]
        A_LOG["Log Analysis Agent"]
        A_RCA["Root Cause Agent"]
        A_DUP["Duplicate Detection Agent"]
        A_REM["Remediation Agent"]
        DIAG["Structured Findings / Diagnosis Module"]
        RES_UI["Results & Recommendations Interface"]
    end

    UI --> API
    API --> STORE
    API --> PROC
    PROC --> SUB_DB

    KB_RAW --> CLEAN --> EMB --> VEC_DB
    VEC_DB --> RAG
    KB_UPD -.-> CLEAN

    PROC -.-> ORCH
    SUB_DB -.-> ORCH
    RAG -.-> ORCH
    ORCH <--> LLM

    ORCH --> A_TRI
    ORCH --> A_LOG
    ORCH --> A_RCA
    ORCH --> A_DUP
    ORCH --> A_REM

    A_TRI --> DIAG
    A_LOG --> DIAG
    A_RCA --> DIAG
    A_DUP --> DIAG
    A_REM --> DIAG

    DIAG --> RES_UI
    RES_UI -.-> KB_UPD

    
```
