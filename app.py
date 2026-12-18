import os
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "storage" / "uploads"
FRONTEND_DIR = BASE_DIR / "frontend"

# Optional ingestion / retrieval imports
try:
    from backend.ingestion.clean import clean_text, redact_secrets  # type: ignore
except Exception:
    clean_text = None
    redact_secrets = None

try:
    from backend.ingestion.index import retrieve_similar_defects  # type: ignore
except Exception:
    retrieve_similar_defects = None

# Orchestrator import (supports backend/orchestrator.py or backend/orchestration.py)
try:
    from backend.orchestrator import run_diagnosis_pipeline  # type: ignore
except Exception:
    try:
        from backend.orchestration import run_diagnosis_pipeline  # type: ignore
    except Exception:
        run_diagnosis_pipeline = None  # type: ignore

app = FastAPI(title="Drushti — Intelligent Bug Diagnosis API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUBMISSIONS_HISTORY: List[Dict[str, Any]] = []
DIAGNOSES_STORE: Dict[str, Dict[str, Any]] = {}

_SEED_ANALYTICS_RECORDS: List[Dict[str, Any]] = [
    {
        "defect_id": "mozilla_884120",
        "ecosystem": "mozilla",
        "component": "auth-service",
        "severity": "Critical",
        "priority": "P1",
        "exception_type": "java.lang.NullPointerException",
        "root_cause": "null_handling",
        "is_duplicate": False,
        "resolution_hours": 18.0,
        "created_at": "2026-11-03T10:00:00Z",
    },
    {
        "defect_id": "apache_54912",
        "ecosystem": "apache",
        "component": "auth-service",
        "severity": "High",
        "priority": "P2",
        "exception_type": "java.lang.NullPointerException",
        "root_cause": "null_handling",
        "is_duplicate": True,
        "resolution_hours": 24.5,
        "created_at": "2026-11-05T14:20:00Z",
    },
    {
        "defect_id": "eclipse_31094",
        "ecosystem": "eclipse",
        "component": "vector-search",
        "severity": "Medium",
        "priority": "P3",
        "exception_type": "TimeoutError",
        "root_cause": "configuration",
        "is_duplicate": False,
        "resolution_hours": 42.0,
        "created_at": "2026-11-12T08:15:00Z",
    },
    {
        "defect_id": "sub_1001",
        "ecosystem": "platform",
        "component": "storage-upload",
        "severity": "High",
        "priority": "P2",
        "exception_type": "PayloadTooLargeError",
        "root_cause": "state_lifecycle",
        "is_duplicate": False,
        "resolution_hours": 30.0,
        "created_at": "2026-11-19T11:45:00Z",
    },
    {
        "defect_id": "apache_61004",
        "ecosystem": "apache",
        "component": "api-gateway",
        "severity": "Critical",
        "priority": "P1",
        "exception_type": "GatewayTimeoutException",
        "root_cause": "concurrency",
        "is_duplicate": True,
        "resolution_hours": 14.0,
        "created_at": "2026-11-26T09:30:00Z",
    },
    {
        "defect_id": "mozilla_901122",
        "ecosystem": "mozilla",
        "component": "auth-service",
        "severity": "Low",
        "priority": "P4",
        "exception_type": "IllegalStateException",
        "root_cause": "state_lifecycle",
        "is_duplicate": False,
        "resolution_hours": 60.0,
        "created_at": "2026-12-03T16:10:00Z",
    },
]

_REMEDIATION_HINTS = {
    "null_handling": "Add null/blank guards and boundary checks before dereferencing.",
    "configuration": "Validate timeout/index refresh settings on startup and deploy.",
    "state_lifecycle": "Guard upload/session state transitions and reset stale buffers.",
    "concurrency": "Add bounded retries, circuit breakers, and thread-safe locks.",
}


def _sanitize_text(text: str) -> str:
    if not text:
        return ""
    out = text.replace("\r\n", "\n").replace("\r", "\n")
    if callable(redact_secrets):
        try:
            out = redact_secrets(out)
        except Exception:
            pass
    if callable(clean_text):
        try:
            out = clean_text(out)
        except Exception:
            pass
    return out


def _to_dict(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if isinstance(obj, dict):
        return obj
    return obj


def _parse_iso_dt(value: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


def _call_retriever(query: str, component: Optional[str], top_k: int) -> List[Dict[str, Any]]:
    if not callable(retrieve_similar_defects):
        return []
    try:
        return retrieve_similar_defects(query, component, top_k) or []
    except TypeError:
        return retrieve_similar_defects(query=query, top_k=top_k) or []


def _run_pipeline(bug_data: Dict[str, Any]) -> Dict[str, Any]:
    if callable(run_diagnosis_pipeline):
        result = run_diagnosis_pipeline(
            bug_data=bug_data,
            retriever_fn=retrieve_similar_defects,
            top_k=5,
        )
        return _to_dict(result)

    # Fallback direct execution only when orchestrator is unavailable
    from backend.agents import (  # type: ignore
        run_duplicate_detection_agent,
        run_log_analysis_agent,
        run_remediation_agent,
        run_root_cause_agent,
        run_triage_agent,
    )

    triage = _to_dict(run_triage_agent(bug_data))
    log_analysis = _to_dict(run_log_analysis_agent(bug_data))

    comp_filter = None
    if isinstance(triage, dict):
        comp_filter = (triage.get("affected_component") or {}).get("primary")
        if comp_filter == "unknown":
            comp_filter = None

    query = (
        f"{bug_data.get('title', '')}\n"
        f"{bug_data.get('description', '')}\n"
        f"{bug_data.get('logs', '')}"
    ).strip()[:2000]

    retrieved_chunks: List[Dict[str, Any]] = []
    if query:
        try:
            retrieved_chunks = _call_retriever(query, comp_filter, 5)
        except Exception:
            retrieved_chunks = []

    root_cause = _to_dict(
        run_root_cause_agent(
            bug_data=bug_data,
            triage_output=triage if isinstance(triage, dict) else {},
            log_analysis_output=log_analysis if isinstance(log_analysis, dict) else {},
            retrieved_chunks=retrieved_chunks,
        )
    )
    duplicate_detection = _to_dict(
        run_duplicate_detection_agent(
            bug_data=bug_data,
            candidates=retrieved_chunks,
        )
    )
    remediation = _to_dict(
        run_remediation_agent(
            bug_data=bug_data,
            triage_output=triage if isinstance(triage, dict) else {},
            log_analysis_output=log_analysis if isinstance(log_analysis, dict) else {},
            root_cause_output=root_cause if isinstance(root_cause, dict) else {},
            duplicate_output=duplicate_detection if isinstance(duplicate_detection, dict) else {},
            retrieved_chunks=retrieved_chunks,
        )
    )

    return {
        "submission_id": bug_data["submission_id"],
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bug_summary": {
            "title": bug_data.get("title", ""),
            "description": bug_data.get("description", ""),
            "environment": bug_data.get("environment", {}),
        },
        "triage": triage,
        "log_analysis": log_analysis,
        "root_cause": root_cause,
        "duplicate_detection": duplicate_detection,
        "remediation": remediation,
        "similar_defects": retrieved_chunks,
        "errors": [],
    }


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "orchestrator_loaded": callable(run_diagnosis_pipeline),
        "retriever_loaded": callable(retrieve_similar_defects),
        "submissions_count": len(SUBMISSIONS_HISTORY),
    }


@app.post("/api/submissions")
@app.post("/api/bugs")
async def create_submission(
    title: str = Form(...),
    description: str = Form(...),
    component: Optional[str] = Form(default=None),
    severity_hint: Optional[str] = Form(default=None),
    env_os: Optional[str] = Form(default=None),
    env_runtime: Optional[str] = Form(default=None),
    stack_trace: str = Form(default=""),
    logs: str = Form(default=""),
    raw_logs: str = Form(default=""),
    log_file: Optional[UploadFile] = File(default=None),
    uploaded_files: Optional[List[UploadFile]] = File(default=None),
) -> Dict[str, Any]:
    if not title.strip() or not description.strip():
        raise HTTPException(status_code=422, detail="Title and description are required.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    submission_id = (
        f"sub_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"
    )
    created_at = datetime.now(timezone.utc).isoformat()

    uploads: List[UploadFile] = []
    if log_file is not None and (log_file.filename or log_file.size):
        uploads.append(log_file)
    if uploaded_files:
        for f in uploaded_files:
            if f is not None and (f.filename or f.size):
                uploads.append(f)

    saved_file_refs: List[str] = []
    attachments: List[str] = []
    uploaded_texts: List[str] = []

    for upload in uploads:
        safe_name = os.path.basename(upload.filename or "upload.log")
        dest = UPLOAD_DIR / f"{submission_id}_{safe_name}"
        raw_bytes = await upload.read()
        dest.write_bytes(raw_bytes)
        saved_file_refs.append(str(dest))
        attachments.append(safe_name)
        uploaded_texts.append(_sanitize_text(raw_bytes.decode("utf-8", errors="replace")))

    clean_trace = _sanitize_text(stack_trace)
    merged_logs = "\n".join(
        part
        for part in [_sanitize_text(logs), _sanitize_text(raw_logs), *uploaded_texts]
        if part.strip()
    )

    clean_component = (
        component.strip()
        if component and component.strip() and "auto-detect" not in component.lower()
        else None
    )
    environment: Dict[str, Any] = {}
    if clean_component:
        environment["component"] = clean_component
    if severity_hint and severity_hint.strip() and "auto-classify" not in severity_hint.lower():
        environment["severity_hint"] = severity_hint.strip()
    if env_os and env_os.strip():
        environment["os"] = env_os.strip()
    if env_runtime and env_runtime.strip():
        environment["runtime"] = env_runtime.strip()

    bug_data: Dict[str, Any] = {
        "submission_id": submission_id,
        "source": "upload" if saved_file_refs else "ui",
        "created_at": created_at,
        "title": title.strip(),
        "description": description.strip(),
        "component": clean_component,
        "environment": environment,
        "stack_trace": clean_trace,
        "logs": merged_logs,
        "artifacts": {
            "stack_traces": [clean_trace] if clean_trace.strip() else [],
            "log_excerpt": merged_logs,
            "raw_file_refs": saved_file_refs,
        },
    }

    try:
        diagnosis = _run_pipeline(bug_data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Diagnosis pipeline failed: {exc}") from exc

    DIAGNOSES_STORE[submission_id] = diagnosis
    record = {
        "submission_id": submission_id,
        "status": diagnosis.get("status", "completed") if isinstance(diagnosis, dict) else "completed",
        "title": bug_data["title"],
        "description": bug_data["description"],
        "component": clean_component or "Auto-detected",
        "source_type": bug_data["source"],
        "stack_trace": clean_trace,
        "raw_logs": merged_logs,
        "attachments": attachments,
        "created_at": created_at,
        "diagnosis": diagnosis,
    }
    SUBMISSIONS_HISTORY.insert(0, record)
    return record


@app.get("/api/submissions")
@app.get("/api/bugs")
def list_submissions(limit: int = Query(default=20, ge=1, le=100)) -> Dict[str, Any]:
    items = SUBMISSIONS_HISTORY[:limit]
    return {"count": len(items), "items": items}


@app.get("/api/analytics")
def get_defect_analytics(
    component: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    ecosystem: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    live_records: List[Dict[str, Any]] = []
    for item in SUBMISSIONS_HISTORY:
        diag = item.get("diagnosis") or {}
        triage = diag.get("triage") or {}
        affected_comp = triage.get("affected_component")
        comp_name = (
            affected_comp.get("primary")
            if isinstance(affected_comp, dict)
            else affected_comp
        ) or item.get("component") or "general"
        root_cause = diag.get("root_cause") or {}
        dup = diag.get("duplicate_detection") or {}
        live_records.append(
            {
                "defect_id": item["submission_id"],
                "ecosystem": "platform",
                "component": comp_name,
                "severity": triage.get("severity") or "Medium",
                "priority": triage.get("priority") or "P3",
                "exception_type": (diag.get("log_analysis") or {}).get("exception_type")
                or (diag.get("log_analysis") or {}).get("primary_exception")
                or "UnhandledError",
                "root_cause": root_cause.get("category") or "unknown",
                "is_duplicate": bool(dup.get("is_duplicate", False)),
                "resolution_hours": 24.0,
                "created_at": item.get("created_at") or datetime.now(timezone.utc).isoformat(),
            }
        )

    records = live_records + _SEED_ANALYTICS_RECORDS

    filtered = [
        r
        for r in records
        if (not component or component.lower() == "all" or r["component"].lower() == component.lower())
        and (not severity or severity.lower() == "all" or r["severity"].lower() == severity.lower())
        and (not ecosystem or ecosystem.lower() == "all" or r["ecosystem"].lower() == ecosystem.lower())
    ]

    total = len(filtered)
    dup_count = sum(1 for r in filtered if r.get("is_duplicate"))
    res_hours = sorted(
        r["resolution_hours"] for r in filtered if r.get("resolution_hours") is not None
    )
    median_hours = res_hours[len(res_hours) // 2] if res_hours else 0.0

    by_severity = Counter(r["severity"] for r in filtered)
    by_priority = Counter(r["priority"] for r in filtered)
    by_component = Counter(r["component"] for r in filtered)
    comp_crit_high = Counter(
        r["component"] for r in filtered if r["severity"] in {"Critical", "High"}
    )
    by_exception = Counter(r["exception_type"] for r in filtered)
    by_root_cause = Counter(r["root_cause"] for r in filtered)

    buckets: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"total_bugs": 0, "critical_bugs": 0}
    )
    for r in filtered:
        dt = _parse_iso_dt(r["created_at"])
        iso_year, iso_week, _ = dt.isocalendar()
        label = f"{iso_year}-W{iso_week:02d}"
        buckets[label]["total_bugs"] += 1
        if r["severity"] == "Critical":
            buckets[label]["critical_bugs"] += 1

    auth_count = by_component.get("auth-service", 0)
    clusters = (
        [
            {
                "cluster_id": "cl_01",
                "label": "Token / session refresh null & expiry errors",
                "size": auth_count,
                "dominant_component": "auth-service",
                "representative_defect_ids": ["mozilla_884120", "apache_54912"],
            }
        ]
        if auth_count > 0
        else []
    )

    return {
        "analytics_run_id": f"ana_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "filters_applied": {
            "component": component,
            "severity": severity,
            "ecosystem": ecosystem,
        },
        "summary_metrics": {
            "total_bugs_analyzed": total,
            "duplicate_rate": round(dup_count / total, 2) if total else 0.0,
            "median_resolution_hours": median_hours,
        },
        "distributions": {
            "by_severity": {
                "Critical": by_severity.get("Critical", 0),
                "High": by_severity.get("High", 0),
                "Medium": by_severity.get("Medium", 0),
                "Low": by_severity.get("Low", 0),
            },
            "by_priority": {
                "P1": by_priority.get("P1", 0),
                "P2": by_priority.get("P2", 0),
                "P3": by_priority.get("P3", 0),
                "P4": by_priority.get("P4", 0),
            },
            "by_component": [
                {
                    "component": comp,
                    "count": cnt,
                    "critical_high_count": comp_crit_high.get(comp, 0),
                }
                for comp, cnt in by_component.most_common(6)
            ],
            "by_exception_type": [
                {"exception_type": exc, "count": cnt}
                for exc, cnt in by_exception.most_common(6)
            ],
            "by_root_cause": [
                {
                    "category": cat,
                    "count": cnt,
                    "common_remediation_summary": _REMEDIATION_HINTS.get(
                        cat, "Review stack frames and apply targeted guard checks."
                    ),
                }
                for cat, cnt in by_root_cause.most_common(6)
            ],
        },
        "semantic_clusters": clusters,
        "time_series": [{"bucket": k, **v} for k, v in sorted(buckets.items())],
    }


@app.get("/api/submissions/{submission_id}")
@app.get("/api/bugs/{submission_id}")
def get_submission(submission_id: str) -> Dict[str, Any]:
    for item in SUBMISSIONS_HISTORY:
        if item["submission_id"] == submission_id:
            return item
    if submission_id in DIAGNOSES_STORE:
        return {"submission_id": submission_id, "diagnosis": DIAGNOSES_STORE[submission_id]}
    raise HTTPException(status_code=404, detail="Submission not found.")


# Mount static frontend last so /health and /api/* routes take priority
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)