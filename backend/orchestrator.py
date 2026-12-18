import inspect as _inspect
import re as _re
from datetime import datetime, timezone
from time import perf_counter as _perf_counter
from typing import Any, Any as _Any, Callable, Dict, List, Optional, Optional as _Optional
from pydantic import BaseModel, Field

from backend.agents import (
    DuplicateDetectionOutput,
    LogAnalysisOutput,
    RemediationOutput,
    RootCauseOutput,
    TriageOutput,
    run_duplicate_detection_agent,
    run_log_analysis_agent,
    run_remediation_agent,
    run_root_cause_agent,
    run_triage_agent,
)
from schemas import (
    AgentExecutionStatus as _AgentExecutionStatus,
    BugSubmission as _BugSubmission,
    FailurePoint as _FailurePoint,
    LogAnalysisOutput as _LogAnalysisOutput,
    OrchestrationStatus as _OrchestrationStatus,
    TriageOutput as _TriageOutput,
    UnifiedBugContext as _UnifiedBugContext,
)


RetrieverFn = Callable[[str, Optional[str], int], List[Dict[str, Any]]]


class DiagnosisReport(BaseModel):
    submission_id: str
    status: str = "completed"  # completed | partial | failed
    generated_at: str
    bug_summary: Dict[str, Any] = Field(default_factory=dict)
    triage: Optional[TriageOutput] = None
    log_analysis: Optional[LogAnalysisOutput] = None
    root_cause: Optional[RootCauseOutput] = None
    duplicate_detection: Optional[DuplicateDetectionOutput] = None
    remediation: Optional[RemediationOutput] = None
    errors: List[Dict[str, str]] = Field(default_factory=list)


def _build_search_query(
    bug_data: Dict[str, Any],
    triage_dict: Dict[str, Any],
    log_dict: Dict[str, Any],
) -> str:
    parts = [
        str(bug_data.get("title") or "").strip(),
        str(bug_data.get("description") or "").strip(),
        str(log_dict.get("exception_type") or "").strip(),
        str(log_dict.get("error_message") or "").strip(),
    ]
    comp = (triage_dict.get("affected_component") or {}).get("primary")
    if comp and comp != "unknown":
        parts.append(f"component: {comp}")
    return "\n".join(p for p in parts if p)[:2000]


def run_diagnosis_pipeline(
    bug_data: Dict[str, Any],
    retriever_fn: Optional[RetrieverFn] = None,
    top_k: int = 5,
    duplicate_min_score: float = 0.88,
    related_min_score: float = 0.72,
) -> DiagnosisReport:
    """
    Executes the end-to-end multi-agent diagnosis workflow:
1. Triage Agent + Log Analysis Agent (Milestone 2 context)
2. Semantic RAG Retrieval over Historical Defect KB
3. Root Cause Agent + Duplicate Detection Agent + Remediation Agent (Milestone 3)
    """
    submission_id = str(bug_data.get("submission_id", "sub_unknown"))
    errors: List[Dict[str, str]] = []

    # 1. Triage Agent
    triage_out: Optional[TriageOutput] = None
    try:
        triage_out = run_triage_agent(bug_data)
    except Exception as exc:
        errors.append({"stage": "triage_agent", "error": str(exc)})
        triage_out = TriageOutput(
            submission_id=submission_id,
            reasoning="Fallback triage output due to agent error.",
        )

    # 2. Log Analysis Agent
    log_out: Optional[LogAnalysisOutput] = None
    try:
        log_out = run_log_analysis_agent(bug_data)
    except Exception as exc:
        errors.append({"stage": "log_analysis_agent", "error": str(exc)})
        log_out = LogAnalysisOutput(
            submission_id=submission_id,
            notes="Fallback log output due to agent error.",
        )

    triage_dict = triage_out.model_dump()
    log_dict = log_out.model_dump()

    # 3. RAG / Semantic Retrieval
    retrieved_chunks: List[Dict[str, Any]] = []
    if retriever_fn is not None:
        try:
            query = _build_search_query(bug_data, triage_dict, log_dict)
            comp_filter = (triage_dict.get("affected_component") or {}).get("primary")
            if comp_filter == "unknown":
                comp_filter = None
            retrieved_chunks = retriever_fn(query, comp_filter, top_k) or []
        except Exception as exc:
            errors.append({"stage": "rag_retrieval", "error": str(exc)})

    # 4. Root Cause Agent
    root_cause_out: Optional[RootCauseOutput] = None
    try:
        root_cause_out = run_root_cause_agent(
            bug_data=bug_data,
            triage_output=triage_dict,
            log_analysis_output=log_dict,
            retrieved_chunks=retrieved_chunks,
        )
    except Exception as exc:
        errors.append({"stage": "root_cause_agent", "error": str(exc)})
        root_cause_out = RootCauseOutput(
            submission_id=submission_id,
            status="failed",
            evidence_summary="Root Cause Agent failed during execution.",
        )

    # 5. Duplicate Detection Agent
    duplicate_out: Optional[DuplicateDetectionOutput] = None
    try:
        duplicate_out = run_duplicate_detection_agent(
            bug_data=bug_data,
            candidates=retrieved_chunks,
            duplicate_min_score=duplicate_min_score,
            related_min_score=related_min_score,
        )
    except Exception as exc:
        errors.append({"stage": "duplicate_detection_agent", "error": str(exc)})
        duplicate_out = DuplicateDetectionOutput(
            submission_id=submission_id,
            status="failed",
            duplicate_status="insufficient_evidence",
        )

    # 6. Remediation Agent
    remediation_out: Optional[RemediationOutput] = None
    try:
        remediation_out = run_remediation_agent(
            bug_data=bug_data,
            triage_output=triage_dict,
            log_analysis_output=log_dict,
            root_cause_output=root_cause_out.model_dump(),
            duplicate_output=duplicate_out.model_dump(),
        )
    except Exception as exc:
        errors.append({"stage": "remediation_agent", "error": str(exc)})
        remediation_out = RemediationOutput(
            submission_id=submission_id,
            status="failed",
        )

    overall_status = "completed" if not errors else "partial"

    return DiagnosisReport(
        submission_id=submission_id,
        status=overall_status,
        generated_at=datetime.now(timezone.utc).isoformat(),
        bug_summary={
            "title": bug_data.get("title", ""),
            "description": bug_data.get("description", ""),
            "environment": bug_data.get("environment", {}),
            "has_stack_trace": bool((bug_data.get("stack_trace") or "").strip()),
            "has_logs": bool((bug_data.get("logs") or "").strip()),
        },
        triage=triage_out,
        log_analysis=log_out,
        root_cause=root_cause_out,
        duplicate_detection=duplicate_out,
        remediation=remediation_out,
        errors=errors,
    )


def _repair_schema_sync(raw_output: _Any, target_type: str) -> _Any:
    raise RuntimeError(f"Schema repair unavailable for {target_type}")


def triage_bug(payload: dict[str, _Any]) -> _TriageOutput:
    res = run_triage_agent(payload)
    if isinstance(res, _TriageOutput):
        return res
    data = res.model_dump() if hasattr(res, "model_dump") else dict(res)
    comp = data.get("affected_component")
    if isinstance(comp, dict):
        comp = comp.get("primary") or "unknown"
    sev = data.get("severity")
    if sev not in ("Critical", "High", "Medium", "Low"):
        sev = "Medium"
    prio = data.get("priority")
    if prio not in ("P0", "P1", "P2", "P3"):
        prio = "P2"
    return _TriageOutput(
        severity=sev,
        priority=prio,
        affected_component=str(comp or "unknown"),
        confidence=float(data.get("confidence", 0.5)),
        reasoning=str(data.get("reasoning") or "Triaged from submission context."),
    )


def analyze_logs(log_payload: str) -> _LogAnalysisOutput:
    cleaned = log_payload.strip()
    py_frames = _re.findall(r'File "([^"]+)", line (\d+), in ([A-Za-z0-9_<>.]+)', cleaned)
    exc_match = _re.search(
        r"\b([A-Za-z0-9_.$]+(?:Error|Exception|Throwable|Failure))\b(?::\s*(.*))?",
        cleaned,
    )
    failure_point = _FailurePoint()
    code_path: list[str] = []
    if py_frames:
        for file_path, line_str, func_name in py_frames:
            short_file = file_path.split("/")[-1].split("\\")[-1]
            code_path.append(f"{short_file}:{func_name}:{line_str}")
        last_file, last_line, last_func = py_frames[-1]
        failure_point = _FailurePoint(
            file=last_file.split("/")[-1].split("\\")[-1],
            method=last_func,
            line=int(last_line),
        )
    return _LogAnalysisOutput(
        exception_type=exc_match.group(1) if exc_match else None,
        error_message=(exc_match.group(2) or cleaned.splitlines()[0][:240]) if cleaned else None,
        failure_point=failure_point,
        affected_code_path=code_path,
        confidence=0.9 if (exc_match or code_path) else 0.65,
    )


async def _maybe_await_val(val: _Any) -> _Any:
    if _inspect.isawaitable(val):
        return await val
    return val


async def process_bug_submission(submission: _BugSubmission) -> _UnifiedBugContext:
    now = lambda: datetime.now(timezone.utc)
    triage_status = _AgentExecutionStatus(status="running", started_at=now())
    log_status = _AgentExecutionStatus(status="pending")
    triage_out: _Optional[_TriageOutput] = None
    log_out: _Optional[_LogAnalysisOutput] = None

    t0 = _perf_counter()
    try:
        payload = {
            "submission_id": submission.bug_id,
            "bug_id": submission.bug_id,
            "title": submission.title,
            "description": submission.description,
            "environment": submission.environment,
            "logs": "\n".join(p for p in (submission.stack_trace or "", submission.raw_logs or "") if p.strip()),
        }
        raw_triage = await _maybe_await_val(triage_bug(payload))
        if isinstance(raw_triage, _TriageOutput):
            triage_out = raw_triage
        elif isinstance(raw_triage, dict):
            triage_out = _TriageOutput.model_validate(raw_triage)
        else:
            triage_out = _TriageOutput.model_validate(_repair_schema_sync(raw_triage, "TriageOutput"))
        triage_status.status = "success"
        triage_status.completed_at = now()
        triage_status.latency_ms = round((_perf_counter() - t0) * 1000.0, 3)
    except Exception as exc:
        triage_status.status = "failed"
        triage_status.completed_at = now()
        triage_status.latency_ms = round((_perf_counter() - t0) * 1000.0, 3)
        triage_status.error_note = str(exc)

    combined_logs = "\n\n".join(
        p.strip() for p in (submission.stack_trace or "", submission.raw_logs or "") if p.strip()
    )
    if not combined_logs:
        log_status.status = "skipped"
        log_status.completed_at = now()
        log_status.latency_ms = 0.0
    else:
        log_status.status = "running"
        log_status.started_at = now()
        t1 = _perf_counter()
        try:
            raw_logs = await _maybe_await_val(analyze_logs(combined_logs))
            if isinstance(raw_logs, _LogAnalysisOutput):
                log_out = raw_logs
            elif isinstance(raw_logs, dict):
                log_out = _LogAnalysisOutput.model_validate(raw_logs)
            else:
                log_out = _LogAnalysisOutput.model_validate(_repair_schema_sync(raw_logs, "LogAnalysisOutput"))
            log_status.status = "success"
            log_status.completed_at = now()
            log_status.latency_ms = round((_perf_counter() - t1) * 1000.0, 3)
        except Exception as exc:
            log_status.status = "failed"
            log_status.completed_at = now()
            log_status.latency_ms = round((_perf_counter() - t1) * 1000.0, 3)
            log_status.error_note = str(exc)

    active = [triage_status.status] + ([log_status.status] if log_status.status != "skipped" else [])
    overall = (
        "completed"
        if all(s == "success" for s in active)
        else ("partial_success" if any(s == "success" for s in active) else "failed")
    )

    return _UnifiedBugContext(
        bug_id=submission.bug_id,
        submission=submission,
        triage=triage_out,
        log_analysis=log_out,
        orchestration_status=_OrchestrationStatus(
            triage=triage_status,
            log_analysis=log_status,
            overall_status=overall,
        ),
    )