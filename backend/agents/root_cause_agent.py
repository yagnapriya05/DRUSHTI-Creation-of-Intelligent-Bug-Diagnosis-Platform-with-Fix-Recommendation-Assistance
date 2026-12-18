from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from backend.agents._llm_client import call_llm_json


class SupportingEvidence(BaseModel):
    defect_id: str
    source_type: str = "historical_defect"
    summary: str = ""
    component: str = "unknown"
    error_pattern: str = ""
    resolution_summary: str = ""
    relevance_note: str = ""


class RootCauseHypothesis(BaseModel):
    rank: int = 1
    hypothesis_id: str = "rc_1"
    title: str
    category: str = "unknown"  # null_handling | state_lifecycle | concurrency | configuration | dependency | unknown
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    reasoning: str = ""
    assumptions_or_unknowns: List[str] = Field(default_factory=list)
    supporting_evidence: List[SupportingEvidence] = Field(default_factory=list)


class RetrievedDefectRef(BaseModel):
    defect_id: str
    ecosystem: str = "unknown"
    component: str = "unknown"
    similarity_score: float = 0.0
    chunk_ids: List[str] = Field(default_factory=list)


class RootCauseOutput(BaseModel):
    agent: str = "root_cause_agent"
    submission_id: str
    status: str = "insufficient_evidence"  # success | insufficient_evidence | failed
    hypotheses: List[RootCauseHypothesis] = Field(default_factory=list)
    retrieved_defects: List[RetrievedDefectRef] = Field(default_factory=list)
    evidence_summary: str = ""


SYSTEM_PROMPT = """You are the Root Cause Agent for an Intelligent Bug Diagnosis Platform.
Synthesize the bug report, Triage output, Log Analysis output, and retrieved historical defects.
Rank probable root cause hypotheses from most to least likely.
Clearly separate supporting_evidence (from retrieved historical defects) from reasoning and assumptions_or_unknowns.
If evidence is too weak to form a reliable hypothesis, set status="insufficient_evidence".
Return ONLY valid JSON matching the schema."""


def _build_fallback(
    submission_id: str,
    triage_out: Dict[str, Any],
    log_out: Dict[str, Any],
    retrieved_chunks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    exc_type = log_out.get("exception_type") or "unclassified error"
    comp = (triage_out.get("affected_component") or {}).get("primary", "unknown")

    evidence_list: List[Dict[str, Any]] = []
    retrieved_refs: List[Dict[str, Any]] = []
    seen_ids = set()

    for chunk in retrieved_chunks[:5]:
        did = str(chunk.get("defect_id", "unknown_defect"))
        meta = chunk.get("metadata") or {}
        score = float(chunk.get("similarity_score", 0.0))
        cid = str(chunk.get("chunk_id", ""))

        if did not in seen_ids:
            seen_ids.add(did)
            retrieved_refs.append(
                {
                    "defect_id": did,
                    "ecosystem": str(meta.get("ecosystem", "unknown")),
                    "component": str(meta.get("component", comp)),
                    "similarity_score": round(score, 4),
                    "chunk_ids": [cid] if cid else [],
                }
            )
            evidence_list.append(
                {
                    "defect_id": did,
                    "source_type": "historical_defect",
                    "summary": str(chunk.get("text", ""))[:220],
                    "component": str(meta.get("component", comp)),
                    "error_pattern": exc_type,
                    "resolution_summary": str(meta.get("resolution_summary", "")),
                    "relevance_note": f"Semantic similarity score {score:.2f} with current failure signals.",
                }
            )
        elif cid:
            for ref in retrieved_refs:
                if ref["defect_id"] == did and cid not in ref["chunk_ids"]:
                    ref["chunk_ids"].append(cid)

    if not evidence_list and not log_out.get("logs_present"):
        return {
            "agent": "root_cause_agent",
            "submission_id": submission_id,
            "status": "insufficient_evidence",
            "hypotheses": [],
            "retrieved_defects": [],
            "evidence_summary": "No error logs or matching historical defects available to ground a root cause hypothesis.",
        }

    return {
        "agent": "root_cause_agent",
        "submission_id": submission_id,
        "status": "success",
        "hypotheses": [
            {
                "rank": 1,
                "hypothesis_id": "rc_1",
                "title": f"Failure associated with {exc_type} in {comp}",
                "category": "unknown",
                "confidence": 0.65 if evidence_list else 0.45,
                "reasoning": (
                    f"Log analysis identified {exc_type} while triage mapped the issue to '{comp}'. "
                    "Ranked against similar historical defect records."
                ),
                "assumptions_or_unknowns": [
                    "Exact runtime state or input payload prior to the failure point"
                ],
                "supporting_evidence": evidence_list,
            }
        ],
        "retrieved_defects": retrieved_refs,
        "evidence_summary": f"Retrieved {len(retrieved_refs)} historical defect record(s) for root cause grounding.",
    }


def run_root_cause_agent(
    bug_data: Dict[str, Any],
    triage_output: Dict[str, Any],
    log_analysis_output: Dict[str, Any],
    retrieved_chunks: Optional[List[Dict[str, Any]]] = None,
) -> RootCauseOutput:
    submission_id = str(bug_data.get("submission_id", "sub_unknown"))
    chunks = retrieved_chunks or []
    fallback = _build_fallback(submission_id, triage_output, log_analysis_output, chunks)
    user_prompt = (
        f"Bug Report: {bug_data}\n"
        f"Triage Output: {triage_output}\n"
        f"Log Analysis Output: {log_analysis_output}\n"
        f"Retrieved Historical Chunks: {chunks[:8]}"
    )
    raw = call_llm_json(SYSTEM_PROMPT, user_prompt, fallback_data=fallback)
    return RootCauseOutput.model_validate(raw)