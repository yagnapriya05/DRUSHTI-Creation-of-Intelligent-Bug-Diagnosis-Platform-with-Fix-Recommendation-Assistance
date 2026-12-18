from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


SeverityLevel = Literal["Critical", "High", "Medium", "Low"]
PriorityLevel = Literal["P0", "P1", "P2", "P3"]
AgentRunState = Literal["pending", "running", "success", "partial", "skipped", "failed"]


# 1. Incoming Bug Submission Input
class BugSubmission(BaseModel):
    bug_id: str = Field(..., min_length=1, description="Unique identifier for the bug report")
    title: str = Field(..., min_length=1, description="Concise summary of the reported bug")
    description: str = Field(default="", description="Detailed bug description and reproduction steps")
    raw_logs: Optional[str] = Field(default=None, description="Raw application or server logs")
    stack_trace: Optional[str] = Field(default=None, description="Extracted or raw stack trace")
    environment: Optional[str] = Field(default=None, description="Target environment, e.g., prod, staging")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional submission metadata")


# 2. TriageOutput Schema (M2.1)
class TriageOutput(BaseModel):
    severity: SeverityLevel = Field(..., description="Technical impact / blast radius")
    priority: PriorityLevel = Field(..., description="Scheduling urgency based on impact and business context")
    affected_component: str = Field(
        ...,
        min_length=1,
        description="Canonical Milestone 1 component name or 'unknown'",
    )
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score between 0.0 and 1.0")
    reasoning: str = Field(
        ...,
        min_length=1,
        description="Concise explanation linking report/log evidence to severity, priority, and component",
    )


# 3. LogAnalysisOutput Schema (M2.2)
class FailurePoint(BaseModel):
    file: Optional[str] = Field(default=None, description="Source file where failure occurred")
    class_name: Optional[str] = Field(default=None, description="Class or module name if applicable")
    method: Optional[str] = Field(default=None, description="Function or method name")
    line: Optional[int] = Field(default=None, ge=1, description="Line number if available")


class LogAnalysisOutput(BaseModel):
    exception_type: Optional[str] = Field(default=None, description="Exception or error class/type")
    error_message: Optional[str] = Field(default=None, description="Cleaned core error message")
    failure_point: FailurePoint = Field(
        default_factory=FailurePoint,
        description="Identified location of the failure",
    )
    affected_code_path: list[str] = Field(
        default_factory=list,
        description="Ordered sequence of frames or call steps leading to the failure",
    )
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score between 0.0 and 1.0")


# 4. UnifiedBugContext Schema (M2.3)
class AgentExecutionStatus(BaseModel):
    status: AgentRunState = Field(default="pending")
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    latency_ms: Optional[float] = Field(default=None, ge=0.0)
    error_note: Optional[str] = Field(default=None)


class OrchestrationStatus(BaseModel):
    triage: AgentExecutionStatus = Field(default_factory=AgentExecutionStatus)
    log_analysis: AgentExecutionStatus = Field(default_factory=AgentExecutionStatus)
    overall_status: Literal["completed", "partial_success", "failed"] = Field(default="completed")


class UnifiedBugContext(BaseModel):
    schema_version: str = Field(default="1.0")
    bug_id: str = Field(..., min_length=1)
    submission: BugSubmission
    triage: Optional[TriageOutput] = None
    log_analysis: Optional[LogAnalysisOutput] = None
    orchestration_status: OrchestrationStatus = Field(default_factory=OrchestrationStatus)


