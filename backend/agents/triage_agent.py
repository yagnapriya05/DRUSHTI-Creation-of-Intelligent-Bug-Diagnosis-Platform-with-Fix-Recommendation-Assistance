from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from backend.agents._llm_client import call_llm_json


class AffectedComponent(BaseModel):
    primary: str = "unknown"
    secondary: List[str] = Field(default_factory=list)
    is_known_component: bool = False


class TriageOutput(BaseModel):
    agent: str = "triage_agent"
    submission_id: str
    severity: str = "Medium"  # Critical | High | Medium | Low
    priority: str = "Medium"  # Critical/Urgent | High | Medium | Low
    impact_level: str = "medium"
    urgency_level: str = "medium"
    affected_component: AffectedComponent = Field(default_factory=AffectedComponent)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    reasoning: str = ""
    missing_information: List[str] = Field(default_factory=list)


COMPONENT_CATALOG = {
    "auth-service": "Authentication, session refresh, tokens, login/logout",
    "api-gateway": "Routing, rate limiting, request headers, gateway proxies",
    "ingestion-pipeline": "Dataset cleaning, chunking, embedding generation, vector indexing",
    "storage-upload": "File upload validation, log/attachment storage, persistence",
    "ui-submission": "Frontend submission form, diagnosis display, analytics UI",
    "core-runtime": "General application runtime, background jobs, configuration",
}


SYSTEM_PROMPT = """You are the Triage Agent for an Intelligent Bug Diagnosis Platform.
Classify the submitted bug report into:
- severity: Critical | High | Medium | Low
- priority: Critical | High | Medium | Low
- impact_level and urgency_level: low | medium | high | critical
- affected_component: map to known components when clear, else "unknown"
- confidence: float between 0.0 and 1.0 based on evidence clarity
- reasoning: concise 2-3 sentence explanation grounded in the bug report
- missing_information: list of helpful details missing from the report

Return ONLY valid JSON matching the requested schema."""


def _heuristic_triage(bug_data: Dict[str, Any]) -> Dict[str, Any]:
    submission_id = str(bug_data.get("submission_id", "sub_unknown"))
    text = " ".join(
        [
            str(bug_data.get("title", "")),
            str(bug_data.get("description", "")),
            str(bug_data.get("stack_trace", "")),
            str(bug_data.get("logs", "")),
        ]
    ).lower()

    if any(k in text for k in ["outofmemory", "data loss", "security", "crash", "down", "500", "nullpointerexception"]):
        severity, priority, conf = "High", "High", 0.72
    elif any(k in text for k in ["typo", "cosmetic", "alignment", "minor", "label"]):
        severity, priority, conf = "Low", "Low", 0.75
    else:
        severity, priority, conf = "Medium", "Medium", 0.65

    hint = str(bug_data.get("component_hint") or "").strip().lower()
    matched_comp = "unknown"
    is_known = False
    if hint in COMPONENT_CATALOG:
        matched_comp, is_known = hint, True
    else:
        for comp in COMPONENT_CATALOG:
            token = comp.split("-")[0]
            if token in text:
                matched_comp, is_known = comp, True
                break

    missing = []
    if not bug_data.get("environment"):
        missing.append("Environment / runtime version details")
    if not (bug_data.get("stack_trace") or bug_data.get("logs")):
        missing.append("Stack trace or application error logs")

    return {
        "agent": "triage_agent",
        "submission_id": submission_id,
        "severity": severity,
        "priority": priority,
        "impact_level": severity.lower(),
        "urgency_level": priority.lower(),
        "affected_component": {
            "primary": matched_comp,
            "secondary": [],
            "is_known_component": is_known,
        },
        "confidence": conf,
        "reasoning": (
            f"Classified as {severity} severity and {priority} priority based on reported "
            f"symptoms and error indicators. Mapped primary component to '{matched_comp}'."
        ),
        "missing_information": missing,
    }


def run_triage_agent(bug_data: Dict[str, Any]) -> TriageOutput:
    fallback = _heuristic_triage(bug_data)
    user_prompt = (
        f"Known component catalog: {COMPONENT_CATALOG}\n"
        f"Bug submission:\n{bug_data}"
    )
    raw = call_llm_json(SYSTEM_PROMPT, user_prompt, fallback_data=fallback)
    return TriageOutput.model_validate(raw)