import asyncio
import json
import os
import random
import time
from typing import Any

from google import genai
from google.genai import types
from pydantic import ValidationError

from schemas import (
    AgentExecutionStatus,
    BugSubmission,
    LogAnalysisOutput,
    OrchestrationStatus,
    TriageOutput,
    UnifiedBugContext,
)
from agents.triage_agent import triage_bug
from agents.log_analysis_agent import analyze_logs


def _get_genai_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")
    return genai.Client(api_key=api_key)


def _summarize_logs_for_triage(submission: BugSubmission, max_chars: int = 1500) -> str:
    """Create a compact signal summary so Triage gets error context without full trace bloat."""
    parts: list[str] = []
    if submission.stack_trace:
        trace_lines = [line.strip() for line in submission.stack_trace.strip().splitlines() if line.strip()]
        tail = "\n".join(trace_lines[-12:])
        parts.append(f"Stack trace tail:\n{tail}")
    if submission.raw_logs:
        log_lines = [line.strip() for line in submission.raw_logs.strip().splitlines() if line.strip()]
        interesting = [
            ln for ln in log_lines
            if any(k in ln.upper() for k in ("ERROR", "ERR", "WARN", "EXCEPTION", "TRACEBACK", "FATAL", "500", "TIMEOUT"))
        ]
        selected = interesting[-15:] if interesting else log_lines[-15:]
        parts.append(f"Key log lines:\n" + "\n".join(selected))
    combined = "\n\n".join(parts)
    return combined[:max_chars] if len(combined) > max_chars else combined


def _build_log_payload(submission: BugSubmission) -> str:
    """Combine stack trace, raw logs, and relevant description text for Log Analysis."""
    sections: list[str] = []
    if submission.stack_trace and submission.stack_trace.strip():
        sections.append(f"STACK TRACE:\n{submission.stack_trace.strip()}")
    if submission.raw_logs and submission.raw_logs.strip():
        sections.append(f"RAW LOGS:\n{submission.raw_logs.strip()}")
    if submission.description and submission.description.strip():
        sections.append(f"BUG DESCRIPTION CONTEXT:\n{submission.description.strip()}")
    return "\n\n".join(sections)


def _has_log_input(submission: BugSubmission) -> bool:
    has_trace = bool(submission.stack_trace and submission.stack_trace.strip())
    has_raw = bool(submission.raw_logs and submission.raw_logs.strip())
    return has_trace or has_raw


def _repair_schema_sync(
    raw_or_error_text: str,
    target_model: type[TriageOutput] | type[LogAnalysisOutput],
    model_name: str = "gemini-2.5-flash",
) -> TriageOutput | LogAnalysisOutput:
    """Single schema-repair attempt when structured parsing/validation fails."""
    client = _get_genai_client()
    prompt = (
        f"Convert or fix the following output so it strictly conforms to the required JSON schema.\n"
        f"Do not invent ungrounded facts; use null or 'unknown' if a field cannot be determined.\n\n"
        f"Input / Failure Context:\n{raw_or_error_text}"
    )
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=target_model,
        ),
    )
    if response.parsed is not None and isinstance(response.parsed, target_model):
        return response.parsed
    return target_model.model_validate_json(response.text or "{}")


async def _call_with_resilience(
    agent_fn: Any,
    agent_args: tuple[Any, ...],
    agent_kwargs: dict[str, Any],
    output_model: type[TriageOutput] | type[LogAnalysisOutput],
    max_retries: int = 3,
    base_delay: float = 0.75,
) -> tuple[Any | None, AgentExecutionStatus]:
    """Execute an agent with exponential backoff retries, schema-repair fallback, and timing."""
    start_perf = time.perf_counter()
    last_error: str | None = None

    for attempt in range(max_retries):
        try:
            result = await asyncio.to_thread(agent_fn, *agent_args, **agent_kwargs)
            if not isinstance(result, output_model):
                result = output_model.model_validate(result)
            elapsed_ms = round((time.perf_counter() - start_perf) * 1000, 2)
            return result, AgentExecutionStatus(
                status="success",
                latency_ms=elapsed_ms,
                error_note=None,
            )
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            last_error = f"Schema/parse error on attempt {attempt + 1}: {exc}"
            try:
                repaired = await asyncio.to_thread(
                    _repair_schema_sync,
                    f"Validation error: {exc}\nArgs summary: {str(agent_args)[:1000]}",
                    output_model,
                )
                elapsed_ms = round((time.perf_counter() - start_perf) * 1000, 2)
                return repaired, AgentExecutionStatus(
                    status="success",
                    latency_ms=elapsed_ms,
                    error_note="Recovered via schema-repair retry",
                )
            except Exception as repair_exc:
                last_error = f"{last_error}; schema-repair failed: {repair_exc}"
                break
        except Exception as exc:
            last_error = f"Transient/agent error on attempt {attempt + 1}: {type(exc).__name__}: {exc}"
            if attempt < max_retries - 1:
                sleep_for = base_delay * (2 ** attempt) + random.uniform(0.05, 0.25)
                await asyncio.sleep(sleep_for)

    elapsed_ms = round((time.perf_counter() - start_perf) * 1000, 2)
    return None, AgentExecutionStatus(
        status="failed",
        latency_ms=elapsed_ms,
        error_note=last_error or "Unknown agent failure",
    )


async def _run_triage_branch(submission: BugSubmission) -> tuple[TriageOutput | None, AgentExecutionStatus]:
    triage_payload = {
        "bug_id": submission.bug_id,
        "title": submission.title,
        "description": submission.description,
        "environment": submission.environment,
        "metadata": submission.metadata,
        "log_summary": _summarize_logs_for_triage(submission),
    }
    return await _call_with_resilience(
        agent_fn=triage_bug,
        agent_args=(triage_payload,),
        agent_kwargs={},
        output_model=TriageOutput,
    )


async def _run_log_analysis_branch(submission: BugSubmission) -> tuple[LogAnalysisOutput | None, AgentExecutionStatus]:
    if not _has_log_input(submission):
        return None, AgentExecutionStatus(
            status="skipped",
            latency_ms=0.0,
            error_note="No stack_trace or raw_logs provided; log analysis skipped.",
        )

    log_payload = _build_log_payload(submission)
    return await _call_with_resilience(
        agent_fn=analyze_logs,
        agent_args=(log_payload,),
        agent_kwargs={},
        output_model=LogAnalysisOutput,
    )


def _compute_overall_status(
    triage_status: AgentExecutionStatus,
    log_status: AgentExecutionStatus,
) -> str:
    triage_ok = triage_status.status == "success"
    log_ok_or_skipped = log_status.status in ("success", "skipped")

    if triage_ok and log_ok_or_skipped:
        return "completed"
    if triage_ok or log_status.status == "success":
        return "partial_success"
    return "failed"


async def process_bug_submission(submission: BugSubmission) -> UnifiedBugContext:
    """Orchestrate Triage and Log Analysis in parallel and return UnifiedBugContext."""
    (triage_result, triage_status), (log_result, log_status) = await asyncio.gather(
        _run_triage_branch(submission),
        _run_log_analysis_branch(submission),
    )

    overall_status = _compute_overall_status(triage_status, log_status)

    orch_status = OrchestrationStatus(
        triage=triage_status,
        log_analysis=log_status,
        overall_status=overall_status,
    )

    return UnifiedBugContext(
        schema_version="1.0",
        bug_id=submission.bug_id,
        submission=submission,
        triage=triage_result,
        log_analysis=log_result,
        orchestration_status=orch_status,
    )


def process_bug_submission_sync(submission: BugSubmission) -> UnifiedBugContext:
    """Synchronous wrapper for scripts or non-async callers."""
    return asyncio.run(process_bug_submission(submission))