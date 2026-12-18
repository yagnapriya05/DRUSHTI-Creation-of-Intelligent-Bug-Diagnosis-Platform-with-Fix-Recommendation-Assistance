from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from backend.agents._llm_client import call_llm_json


class TargetScope(BaseModel):
    component: str = "unknown"
    modules_or_files: List[str] = Field(default_factory=list)
    config_or_schema_changes: List[str] = Field(default_factory=list)


class SupportingHistoricalFix(BaseModel):
    defect_id: str
    resolution_summary: str = ""
    relevance_note: str = ""


class RemediationItem(BaseModel):
    recommendation_id: str = "rem_1"
    title: str
    grounding_type: str = "best_practice_and_code_context"
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    target_scope: TargetScope = Field(default_factory=TargetScope)
    action_steps: List[str] = Field(default_factory=list)
    verification_steps: List[str] = Field(default_factory=list)
    supporting_historical_fixes: List[SupportingHistoricalFix] = Field(default_factory=list)
    caveats: List[str] = Field(default_factory=list)


class RemediationOutput(BaseModel):
    agent: str = "remediation_agent"
    submission_id: str
    status: str = "insufficient_evidence"  # success | insufficient_evidence | failed
    recommendations: List[RemediationItem] = Field(default_factory=list)


SYSTEM_PROMPT = """You are the Remediation Agent for an Intelligent Bug Diagnosis Platform.
Generate concrete, actionable fix recommendations and verification steps using:
- Triage and Log Analysis findings
- Root Cause hypotheses
- Historical resolutions from matching/retrieved defects

Tag each recommendation's grounding_type accurately:
- historical_resolution
- best_practice_and_code_context
- agent_hypothesis

Do not invent confirmed fixes when evidence is missing; include clear caveats.
Return ONLY valid JSON matching the schema."""


def _as_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        dumped = value.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    return {}


def _extract_historical_fixes(
    root_cause_data: Dict[str, Any],
    retrieved_chunks: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    hist_fixes: List[Dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    hypotheses = root_cause_data.get("hypotheses") or []
    for h in hypotheses:
        if not isinstance(h, dict):
            continue
        for ev in h.get("supporting_evidence") or []:
            if isinstance(ev, dict) and ev.get("resolution_summary"):
                defect_id = str(ev.get("defect_id", "unknown"))
                summary = str(ev.get("resolution_summary", ""))
                key = (defect_id, summary)
                if key not in seen_keys:
                    seen_keys.add(key)
                    hist_fixes.append(
                        {
                            "defect_id": defect_id,
                            "resolution_summary": summary,
                            "relevance_note": str(ev.get("relevance_note", "")),
                        }
                    )

    for chunk in retrieved_chunks:
        if not isinstance(chunk, dict):
            continue
        meta = chunk.get("metadata") if isinstance(chunk.get("metadata"), dict) else {}
        resolution = (
            chunk.get("resolution_summary")
            or meta.get("resolution_summary")
            or (chunk.get("text") if meta.get("chunk_type") == "resolution" else "")
            or ""
        )
        if resolution:
            defect_id = str(
                chunk.get("defect_id")
                or meta.get("defect_id")
                or chunk.get("id")
                or "unknown"
            )
            summary = str(resolution)
            key = (defect_id, summary)
            if key not in seen_keys:
                seen_keys.add(key)
                hist_fixes.append(
                    {
                        "defect_id": defect_id,
                        "resolution_summary": summary,
                        "relevance_note": "Retrieved from historical defect knowledge base.",
                    }
                )

    return hist_fixes


def _build_fallback(
    submission_id: str,
    triage_data: Dict[str, Any],
    log_data: Dict[str, Any],
    root_cause_data: Dict[str, Any],
    retrieved_chunks: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    raw_comp = triage_data.get("affected_component")
    if isinstance(raw_comp, dict):
        comp = str(raw_comp.get("primary") or "unknown")
    else:
        comp = str(raw_comp or "unknown")

    hypotheses = root_cause_data.get("hypotheses") or []
    failure_pt = log_data.get("failure_point") or {}
    target_files = [
        str(f)
        for f in (failure_pt.get("file_name"), failure_pt.get("file"))
        if f
    ]

    hist_fixes = _extract_historical_fixes(root_cause_data, retrieved_chunks or [])

    if not hypotheses and not log_data.get("logs_present") and not hist_fixes:
        return {
            "agent": "remediation_agent",
            "submission_id": submission_id,
            "status": "insufficient_evidence",
            "recommendations": [],
        }

    top_title = (
        hypotheses[0].get("title")
        if hypotheses and isinstance(hypotheses[0], dict) and hypotheses[0].get("title")
        else f"Investigate and guard failure in {comp}"
    )
    grounding = "historical_resolution" if hist_fixes else "best_practice_and_code_context"

    return {
        "agent": "remediation_agent",
        "submission_id": submission_id,
        "status": "success",
        "recommendations": [
            {
                "recommendation_id": "rem_1",
                "title": f"Remediate: {top_title}",
                "grounding_type": grounding,
                "confidence": 0.65 if hist_fixes else 0.5,
                "target_scope": {
                    "component": comp,
                    "modules_or_files": target_files,
                    "config_or_schema_changes": [],
                },
                "action_steps": [
                    "Inspect the failing code path and add defensive validation/error handling around null, invalid, or unexpected states.",
                    "Add targeted unit or integration tests covering the reproduced failure condition.",
                ],
                "verification_steps": [
                    "Re-run the reproduction scenario or log test case and verify clean handling without unhandled errors."
                ],
                "supporting_historical_fixes": hist_fixes[:3],
                "caveats": [
                    "Verify exact caller expectations and edge cases before deploying to production."
                ],
            }
        ],
    }


def run_remediation_agent(
    bug_data: Dict[str, Any],
    triage_out: Optional[Dict[str, Any]] = None,
    log_analysis_output: Optional[Dict[str, Any]] = None,
    root_cause_output: Optional[Dict[str, Any]] = None,
    duplicate_output: Optional[Dict[str, Any]] = None,
    retrieved_chunks: Optional[List[Dict[str, Any]]] = None,
    *,
    triage_output: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> RemediationOutput:
    effective_triage = _as_dict(triage_out if triage_out is not None else triage_output)
    effective_logs = _as_dict(log_analysis_output)
    effective_rc = _as_dict(root_cause_output)
    effective_dup = _as_dict(duplicate_output)
    effective_chunks = retrieved_chunks or []

    submission_id = str(bug_data.get("submission_id", "sub_unknown"))
    fallback = _build_fallback(
        submission_id,
        effective_triage,
        effective_logs,
        effective_rc,
        retrieved_chunks=effective_chunks,
    )
    user_prompt = (
        f"Bug Report: {bug_data}\n"
        f"Triage: {effective_triage}\n"
        f"Log Analysis: {effective_logs}\n"
        f"Root Cause: {effective_rc}\n"
        f"Duplicate Detection: {effective_dup}\n"
        f"Retrieved Historical Chunks: {effective_chunks}"
    )
    raw = call_llm_json(SYSTEM_PROMPT, user_prompt, fallback_data=fallback)
    return RemediationOutput.model_validate(raw)