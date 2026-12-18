import inspect
import re
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

from schemas import (
    AgentExecutionStatus,
    BugSubmission,
    FailurePoint,
    LogAnalysisOutput,
    OrchestrationStatus,
    TriageOutput,
    UnifiedBugContext,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _elapsed_ms(start_perf: float) -> float:
    return round((perf_counter() - start_perf) * 1000.0, 3)


def _repair_schema_sync(raw_output: Any, target_type: str) -> Any:
    """Hook used in tests to simulate schema-repair fallback behavior."""
    raise RuntimeError(f"Schema repair unavailable for {target_type}")


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def triage_bug(payload: dict[str, Any]) -> TriageOutput:
    """Default triage implementation used when not patched."""
    text = f"{payload.get('title', '')} {payload.get('description', '')} {payload.get('logs', '')}".lower()
    env = str(payload.get("environment") or "").lower()

    if "504" in text or "timeout" in text or "outage" in text:
        severity = "High" if env == "prod" else "Medium"
        priority = "P1" if env == "prod" else "P2"
        component = "payment-service" if "payment" in text or "checkout" in text else "api-gateway"
        confidence = 0.85
        reasoning = "Detected timeout/504 failure indicators affecting request completion."
    elif "401" in text or "token" in text or "auth" in text:
        severity = "High"
        priority = "P1"
        component = "auth-service"
        confidence = 0.84
        reasoning = "Detected authentication or session token failure affecting user sessions."
    else:
        severity = "Low"
        priority = "P3"
        component = "frontend-ui" if "ui" in text or "avatar" in text or "screen" in text else "unknown"
        confidence = 0.78
        reasoning = "Classified from bug summary and environment context."

    return TriageOutput(
        severity=severity,
        priority=priority,
        affected_component=component,
        confidence=confidence,
        reasoning=reasoning,
    )


def analyze_logs(log_payload: str) -> LogAnalysisOutput:
    """Default log/stack-trace analysis implementation used when not patched."""
    cleaned = log_payload.strip()
    py_frames = re.findall(r'File "([^"]+)", line (\d+), in ([A-Za-z0-9_<>.]+)', cleaned)
    java_frames = re.findall(
        r"at ([A-Za-z0-9_.$]+)\.([A-Za-z0-9_$<>]+)\(([^:()]+):(\d+)\)",
        cleaned,
    )
    exc_match = re.search(
        r"\b([A-Za-z0-9_.$]+(?:Error|Exception|Throwable|Failure))\b(?::\s*(.*))?",
        cleaned,
    )

    exception_type = exc_match.group(1) if exc_match else None
    error_message = (exc_match.group(2) or "").strip() if exc_match else None
    code_path: list[str] = []
    failure_point = FailurePoint()

    if py_frames:
        for file_path, line_str, func_name in py_frames:
            short_file = file_path.split("/")[-1].split("\\")[-1]
            code_path.append(f"{short_file}:{func_name}:{line_str}")
        last_file, last_line, last_func = py_frames[-1]
        failure_point = FailurePoint(
            file=last_file.split("/")[-1].split("\\")[-1],
            method=last_func,
            line=int(last_line),
        )
    elif java_frames:
        for cls_name, method_name, file_name, line_str in java_frames:
            code_path.append(f"{cls_name}.{method_name}:{line_str}")
        cls_name, method_name, file_name, line_str = java_frames[0]
        failure_point = FailurePoint(
            file=file_name,
            class_name=cls_name,
            method=method_name,
            line=int(line_str),
        )

    if not error_message and cleaned:
        error_message = cleaned.splitlines()[0][:240]

    confidence = 0.9 if (exception_type or code_path) else 0.65
    return LogAnalysisOutput(
        exception_type=exception_type,
        error_message=error_message,
        failure_point=failure_point,
        affected_code_path=code_path,
        confidence=confidence,
    )


def _build_triage_payload(submission: BugSubmission) -> dict[str, Any]:
    combined_logs = "\n".join(
        part.strip()
        for part in (submission.stack_trace or "", submission.raw_logs or "")
        if part and part.strip()
    )
    return {
        "bug_id": submission.bug_id,
        "title": submission.title,
        "description": submission.description,
        "environment": submission.environment,
        "logs": combined_logs,
        "metadata": submission.metadata,
    }


def _extract_log_payload(submission: BugSubmission) -> Optional[str]:
    parts = [
        (submission.stack_trace or "").strip(),
        (submission.raw_logs or "").strip(),
    ]
    non_empty = [p for p in parts if p]
    if not non_empty:
        return None
    return "\n\n".join(non_empty)


async def process_bug_submission(submission: BugSubmission) -> UnifiedBugContext:
    """Runs Triage and Log Analysis into a UnifiedBugContext with per-stage isolation."""
    triage_status = AgentExecutionStatus(status="running", started_at=_utc_now())
    log_status = AgentExecutionStatus(status="pending")

    triage_result: Optional[TriageOutput] = None
    log_result: Optional[LogAnalysisOutput] = None

    # 1. Triage stage
    t0 = perf_counter()
    try:
        raw_triage = await _maybe_await(triage_bug(_build_triage_payload(submission)))
        if isinstance(raw_triage, TriageOutput):
            triage_result = raw_triage
        elif isinstance(raw_triage, dict):
            triage_result = TriageOutput.model_validate(raw_triage)
        else:
            repaired = _repair_schema_sync(raw_triage, "TriageOutput")
            triage_result = TriageOutput.model_validate(repaired)

        triage_status.status = "success"
        triage_status.completed_at = _utc_now()
        triage_status.latency_ms = _elapsed_ms(t0)
    except Exception as exc:
        triage_result = None
        triage_status.status = "failed"
        triage_status.completed_at = _utc_now()
        triage_status.latency_ms = _elapsed_ms(t0)
        triage_status.error_note = str(exc)

    # 2. Log Analysis stage
    combined_logs = _extract_log_payload(submission)
    if combined_logs is None:
        log_status.status = "skipped"
        log_status.completed_at = _utc_now()
        log_status.latency_ms = 0.0
        log_status.error_note = "No stack trace or raw logs provided."
    else:
        log_status.status = "running"
        log_status.started_at = _utc_now()
        t1 = perf_counter()
        try:
            raw_logs = await _maybe_await(analyze_logs(combined_logs))
            if isinstance(raw_logs, LogAnalysisOutput):
                log_result = raw_logs
            elif isinstance(raw_logs, dict):
                log_result = LogAnalysisOutput.model_validate(raw_logs)
            else:
                repaired = _repair_schema_sync(raw_logs, "LogAnalysisOutput")
                log_result = LogAnalysisOutput.model_validate(repaired)

            log_status.status = "success"
            log_status.completed_at = _utc_now()
            log_status.latency_ms = _elapsed_ms(t1)
        except Exception as exc:
            log_result = None
            log_status.status = "failed"
            log_status.completed_at = _utc_now()
            log_status.latency_ms = _elapsed_ms(t1)
            log_status.error_note = str(exc)

    # 3. Overall status calculation
    active_statuses = [triage_status.status]
    if log_status.status != "skipped":
        active_statuses.append(log_status.status)

    if all(s == "success" for s in active_statuses):
        overall_status = "completed"
    elif any(s == "success" for s in active_statuses):
        overall_status = "partial_success"
    else:
        overall_status = "failed"

    orchestration_status = OrchestrationStatus(
        triage=triage_status,
        log_analysis=log_status,
        overall_status=overall_status,
    )

    return UnifiedBugContext(
        bug_id=submission.bug_id,
        submission=submission,
        triage=triage_result,
        log_analysis=log_result,
        orchestration_status=orchestration_status,
    )