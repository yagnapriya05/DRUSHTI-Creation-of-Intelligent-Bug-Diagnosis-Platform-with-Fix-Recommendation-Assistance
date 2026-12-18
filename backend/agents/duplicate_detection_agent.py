from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from backend.agents._llm_client import call_llm_json


class DuplicateMatch(BaseModel):
    rank: int = 1
    defect_id: str
    ecosystem: str = "unknown"
    similarity_score: float = Field(default=0.0, ge=0.0, le=1.0)
    match_classification: str = "related_issue"  # likely_duplicate | related_issue
    summary: str = ""
    affected_component: str = "unknown"
    error_exception_info: str = ""
    root_cause: str = ""
    resolution_summary: str = ""
    why_potential_duplicate: str = ""


class DuplicateDetectionOutput(BaseModel):
    agent: str = "duplicate_detection_agent"
    submission_id: str
    status: str = "no_matches"  # success | no_matches | failed
    duplicate_status: str = "new_issue"  # likely_duplicate | related_issue | new_issue | insufficient_evidence
    thresholds_used: Dict[str, float] = Field(
        default_factory=lambda: {"duplicate_min_score": 0.88, "related_min_score": 0.72}
    )
    matches: List[DuplicateMatch] = Field(default_factory=list)


SYSTEM_PROMPT = """You are the Duplicate Detection Agent for an Intelligent Bug Diagnosis Platform.
Evaluate candidate historical or past bug matches against the incoming bug report and similarity thresholds.
Classify overall duplicate_status as:
- likely_duplicate (top match >= duplicate_min_score and strong symptom/error alignment)
- related_issue (top match >= related_min_score)
- new_issue (no match meets related_min_score)

Explain clearly why each surfaced match is a potential duplicate or related issue.
Return ONLY valid JSON matching the schema."""


def run_duplicate_detection_agent(
    bug_data: Dict[str, Any],
    candidates: Optional[List[Dict[str, Any]]] = None,
    duplicate_min_score: float = 0.88,
    related_min_score: float = 0.72,
) -> DuplicateDetectionOutput:
    submission_id = str(bug_data.get("submission_id", "sub_unknown"))
    raw_candidates = sorted(
        candidates or [],
        key=lambda x: float(x.get("similarity_score", 0.0)),
        reverse=True,
    )

    matches: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_candidates[:5], start=1):
        score = max(0.0, min(1.0, float(item.get("similarity_score", 0.0))))
        if score < related_min_score:
            continue
        cls_label = "likely_duplicate" if score >= duplicate_min_score else "related_issue"
        meta = item.get("metadata") or {}
        matches.append(
            {
                "rank": idx,
                "defect_id": str(item.get("defect_id", f"def_{idx}")),
                "ecosystem": str(meta.get("ecosystem", item.get("ecosystem", "unknown"))),
                "similarity_score": round(score, 4),
                "match_classification": cls_label,
                "summary": str(item.get("summary") or item.get("text", ""))[:220],
                "affected_component": str(meta.get("component", item.get("component", "unknown"))),
                "error_exception_info": str(meta.get("exception_type", item.get("error_exception_info", ""))),
                "root_cause": str(meta.get("root_cause", item.get("root_cause", ""))),
                "resolution_summary": str(meta.get("resolution_summary", item.get("resolution_summary", ""))),
                "why_potential_duplicate": (
                    f"Similarity score {score:.2f} exceeds {related_min_score:.2f} threshold "
                    f"with overlapping bug/error context."
                ),
            }
        )

    if not matches:
        dup_status = "new_issue"
        status = "no_matches"
    elif any(m["match_classification"] == "likely_duplicate" for m in matches):
        dup_status = "likely_duplicate"
        status = "success"
    else:
        dup_status = "related_issue"
        status = "success"

    fallback = {
        "agent": "duplicate_detection_agent",
        "submission_id": submission_id,
        "status": status,
        "duplicate_status": dup_status,
        "thresholds_used": {
            "duplicate_min_score": duplicate_min_score,
            "related_min_score": related_min_score,
        },
        "matches": matches,
    }

    if not matches:
        return DuplicateDetectionOutput.model_validate(fallback)

    user_prompt = (
        f"Incoming Bug: {bug_data}\n"
        f"Thresholds: duplicate_min_score={duplicate_min_score}, related_min_score={related_min_score}\n"
        f"Candidate Matches: {matches}"
    )
    raw = call_llm_json(SYSTEM_PROMPT, user_prompt, fallback_data=fallback)
    return DuplicateDetectionOutput.model_validate(raw)