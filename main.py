import os
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from backend.orchestrator import run_diagnosis_pipeline

try:
    from backend.ingestion.index import retrieve_similar_defects
except ImportError:
    retrieve_similar_defects = None

app = FastAPI(title="Drushti Bug Diagnosis API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
UPLOAD_DIR = PROJECT_ROOT / "storage" / "uploads"
DIAGNOSES_STORE: Dict[str, Dict[str, Any]] = {}
SUBMISSIONS_HISTORY: List[Dict[str, Any]] = []

# Sample historical + platform seed records (used when DB/KB has no records yet)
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


def _parse_iso_dt(value: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


@app.get("/")
def root() -> Dict[str, Any]:
    return {
        "service": "Drushti Bug Diagnosis API",
        "health": "/health",
        "docs": "/docs",
        "frontend": "http://127.0.0.1:3000",
    }


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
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

    files_to_save: List[UploadFile] = []
    if log_file is not None and (log_file.filename or log_file.size):
        files_to_save.append(log_file)
    if uploaded_files:
        for f in uploaded_files:
            if f is not None and (f.filename or f.size):
                files_to_save.append(f)

    uploaded_texts: List[str] = []
    saved_file_paths: List[str] = []
    attachments: List[str] = []

    for upload in files_to_save:
        safe_name = os.path.basename(upload.filename or "upload.log")
        saved_path = str(UPLOAD_DIR / f"{submission_id}_{safe_name}")
        raw_bytes = await upload.read()
        with open(saved_path, "wb") as out:
            out.write(raw_bytes)
        saved_file_paths.append(saved_path)
        attachments.append(safe_name)
        uploaded_texts.append(raw_bytes.decode("utf-8", errors="replace"))

    base_logs = logs or raw_logs or ""
    combined_logs = "\n".join(
        part for part in [base_logs, *uploaded_texts] if part and part.strip()
    )
    source_type = "upload" if saved_file_paths else "api"
    created_at = datetime.now(timezone.utc).isoformat()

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
        "source": source_type,
        "created_at": created_at,
        "title": title.strip(),
        "description": description.strip(),
        "component": clean_component,
        "environment": environment,
        "stack_trace": stack_trace or "",
        "logs": combined_logs,
        "artifacts": {
            "stack_traces": [stack_trace] if (stack_trace or "").strip() else [],
            "log_excerpt": combined_logs,
            "raw_file_refs": saved_file_paths,
        },
    }

    try:
        report = run_diagnosis_pipeline(
            bug_data=bug_data,
            retriever_fn=retrieve_similar_defects,
            top_k=5,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Pipeline failed: {exc}") from exc

    payload = report.model_dump() if hasattr(report, "model_dump") else dict(report)
    DIAGNOSES_STORE[submission_id] = payload

    record = {
        "submission_id": submission_id,
        "status": payload.get("status", "completed"),
        "title": title.strip(),
        "description": description.strip(),
        "source_type": source_type,
        "stack_trace": stack_trace or "",
        "raw_logs": combined_logs,
        "attachments": attachments,
        "created_at": created_at,
        "diagnosis": payload,
    }
    SUBMISSIONS_HISTORY.insert(0, record)
    return record


@app.get("/api/submissions")
@app.get("/api/bugs")
def list_submissions(limit: int = Query(default=20, ge=1, le=100)) -> Dict[str, Any]:
    return {"count": len(SUBMISSIONS_HISTORY[:limit]), "items": SUBMISSIONS_HISTORY[:limit]}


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
        ) or triage.get("component") or "general"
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