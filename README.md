# Drushti — Intelligent Bug Diagnosis Platform with Fix Recommendation Assistance

Drushti is a multi-agent bug diagnosis and fix-recommendation platform that bridges a Python/FastAPI orchestration backend with dual frontend interfaces (a Streamlit submission app and a custom HTML/CSS/JavaScript web UI). It accepts bug summaries, stack traces, raw application logs, and uploaded diagnostic files, runs a coordinated multi-agent diagnosis pipeline, and returns a structured `DiagnosisReport`.

## Problem Statement

Modern software teams handle high volumes of bug reports accompanied by noisy logs, partial stack traces, and recurring incidents across distributed services. Manual triage and root-cause investigation are slow and inconsistent:

* Engineers spend significant time parsing raw log dumps and locating failure points before forming a hypothesis.
* Duplicate or previously diagnosed defects are frequently re-investigated because historical context is not surfaced at submission time.
* Fix recommendations often lack clear grounding in observed evidence or pipeline fallbacks when upstream retrieval/services are unavailable.

**Drushti** addresses this by automating structured bug intake, artifact storage, multi-agent diagnosis, duplicate checking, and remediation guidance through a single API and interactive interfaces.

## Project Overview

Drushti coordinates specialized agents under an orchestration layer and exposes the resulting diagnosis over REST endpoints:

* **Multi-Agent Pipeline (`backend/orchestrator.py` & `backend/agents/`)**:
  * **Triage Agent**: Estimates severity, priority, confidence, and affected component(s).
  * **Log Analysis Agent**: Inspects log presence, extracts exception types/messages, and identifies failure points.
  * **Root Cause Agent**: Generates ranked hypotheses and supporting evidence summaries.
  * **Duplicate Detection Agent**: Checks incoming reports against similar defects (with optional retrieval integration).
  * **Remediation Agent**: Produces actionable fix recommendations with fallback resilience.
* **Backend API (`main.py` / FastAPI)**:
  * Provides CORS-enabled endpoints for health checks, multipart bug submissions, file uploads (`storage/uploads/`), submission history, and diagnosis retrieval.
  * Normalizes `DiagnosisReport` payloads and maintains in-memory stores for diagnoses and recent submissions.
* **Frontends**:
  * **Streamlit App (`app.py`)**: Form-based bug submission, multi-file log uploads, JSON diagnosis inspection, and recent submission history.
  * **Custom Web UI (`frontend/index.html`, `frontend/style.css`, `frontend/script.js`)**: Browser interface supporting live API submissions and findings views.

## Repository Structure
.
├── app.py                  # bug submission & history UI
├── main.py                 # FastAPI application & diagnosis endpoints
├── backend/
│   ├── agents/             # Triage, log analysis, root cause, duplicate, remediation agents
│   ├── ingestion/          # Optional defect indexing/retrieval utilities
│   ├── schemas/            # Pydantic schemas (e.g., DiagnosisReport)
│   └── orchestrator.py     # Multi-agent pipeline runner
├── frontend/
│   ├── index.html          # Custom web UI markup
│   ├── style.css           # Custom web UI styles
│   └── script.js           # API client & report renderer
└── storage/
    └── uploads/            # Uploaded diagnostic artifacts (gitignored)
ARCHITECHTURE OF THE Drushti
<img width="1536" height="1024" alt="image" src="https://github.com/user-attachments/assets/ef308acd-b705-400b-ae69-9425bb976bf8" />
