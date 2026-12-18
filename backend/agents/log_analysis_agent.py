import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from backend.agents._llm_client import call_llm_json


class FailurePoint(BaseModel):
    file_name: Optional[str] = None
    class_name: Optional[str] = None
    method_name: Optional[str] = None
    line_number: Optional[int] = None


class CauseEntry(BaseModel):
    exception_type: str
    error_message: str = ""
    failure_point: Optional[str] = None


class LogAnalysisOutput(BaseModel):
    agent: str = "log_analysis_agent"
    submission_id: str
    logs_present: bool = False
    log_format_detected: str = "none"
    exception_type: Optional[str] = None
    error_message: Optional[str] = None
    failure_point: FailurePoint = Field(default_factory=FailurePoint)
    affected_code_path: List[str] = Field(default_factory=list)
    cause_chain: List[CauseEntry] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    notes: str = ""


SYSTEM_PROMPT = """You are the Log Analysis Agent for an Intelligent Bug Diagnosis Platform.
Analyze stack traces, error messages, and application logs.
Extract:
- exception_type: exact exception or error class/type
- error_message: concise error message
- failure_point: {file_name, class_name, method_name, line_number}
- affected_code_path: ordered list of relevant frames leading to the failure
- cause_chain: list of {exception_type, error_message, failure_point} if nested causes exist
- confidence: float 0.0-1.0

If no stack trace or error log is provided, set logs_present=false and do NOT invent stack frames.
Return ONLY valid JSON matching the schema."""


def _parse_logs_heuristically(submission_id: str, raw_text: str) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    if not cleaned:
        return {
            "agent": "log_analysis_agent",
            "submission_id": submission_id,
            "logs_present": False,
            "log_format_detected": "none",
            "exception_type": None,
            "error_message": None,
            "failure_point": {},
            "affected_code_path": [],
            "cause_chain": [],
            "confidence": 0.0,
            "notes": "No stack trace or error logs provided; log analysis skipped.",
        }

    # Python traceback style: File "path/file.py", line 42, in func_name
    py_frames = re.findall(
        r'File "([^"]+)", line (\d+), in ([A-Za-z0-9_<>.]+)', cleaned
    )
    # JVM / Java style: at pkg.Class.method(File.java:84)
    java_frames = re.findall(
        r"at ([A-Za-z0-9_.$]+)\.([A-Za-z0-9_$<>]+)\(([^:()]+):(\d+)\)", cleaned
    )

    exc_match = re.search(
        r"\b([A-Za-z0-9_.$]+(?:Error|Exception|Throwable|Failure))\b(?::\s*(.*))?",
        cleaned,
    )
    exception_type = exc_match.group(1) if exc_match else None
    error_message = (exc_match.group(2) or "").strip() if exc_match else None

    code_path: List[str] = []
    failure_point: Dict[str, Any] = {}
    fmt = "plain_text_log"

    if py_frames:
        fmt = "python_traceback"
        for file_path, line_no, func_name in py_frames:
            short_file = file_path.split("/")[-1].split("\\")[-1]
            code_path.append(f"{short_file}:{func_name} (line {line_no})")
        last_file, last_line, last_func = py_frames[-1]
        failure_point = {
            "file_name": last_file.split("/")[-1].split("\\")[-1],
            "class_name": None,
            "method_name": last_func,
            "line_number": int(last_line),
        }
    elif java_frames:
        fmt = "jvm_stacktrace"
        for cls_full, method_name, file_name, line_no in java_frames:
            code_path.append(f"{cls_full}.{method_name}({file_name}:{line_no})")
        cls_full, method_name, file_name, line_no = java_frames[0]
        failure_point = {
            "file_name": file_name,
            "class_name": cls_full,
            "method_name": method_name,
            "line_number": int(line_no),
        }
    elif cleaned.lstrip().startswith("{"):
        fmt = "json_log"

    conf = 0.8 if (exception_type or code_path) else 0.45
    return {
        "agent": "log_analysis_agent",
        "submission_id": submission_id,
        "logs_present": True,
        "log_format_detected": fmt,
        "exception_type": exception_type,
        "error_message": error_message or cleaned.splitlines()[0][:240],
        "failure_point": failure_point,
        "affected_code_path": code_path,
        "cause_chain": [],
        "confidence": conf,
        "notes": f"Extracted using {fmt} parser.",
    }


def run_log_analysis_agent(bug_data: Dict[str, Any]) -> LogAnalysisOutput:
    submission_id = str(bug_data.get("submission_id", "sub_unknown"))
    combined_logs = "\n".join(
        part.strip()
        for part in [
            str(bug_data.get("stack_trace") or ""),
            str(bug_data.get("logs") or ""),
        ]
        if part and part.strip()
    )
    fallback = _parse_logs_heuristically(submission_id, combined_logs)
    if not fallback["logs_present"]:
        return LogAnalysisOutput.model_validate(fallback)

    user_prompt = (
        f"Submission ID: {submission_id}\n"
        f"Stack Trace & Logs:\n{combined_logs[:8000]}"
    )
    raw = call_llm_json(SYSTEM_PROMPT, user_prompt, fallback_data=fallback)
    return LogAnalysisOutput.model_validate(raw)