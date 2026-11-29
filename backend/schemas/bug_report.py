from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field
from schemas import BugSubmission, TriageOutput, LogAnalysisOutput, UnifiedBugContext

class SubmissionSource(str, Enum):
    PASTE = "paste"
    FILE = "file"
    HYBRID = "hybrid"


class SubmissionStatus(str, Enum):
    RECEIVED = "received"
    VALIDATED = "validated"
    REJECTED = "rejected"
    QUEUED_FOR_DIAGNOSIS = "queued_for_diagnosis"


class AttachmentMeta(BaseModel):
    file_id: str
    filename: str
    content_type: str
    size_bytes: int = Field(ge=0)
    storage_path: str
    sha256: str | None = None


class SubmittedBugReport(BaseModel):
    submission_id: str
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    stack_trace: str | None = None
    raw_logs: str | None = None
    attachments: list[AttachmentMeta] = Field(default_factory=list)
    environment_meta: dict[str, Any] = Field(default_factory=dict)
    source_type: SubmissionSource = SubmissionSource.PASTE
    status: SubmissionStatus = SubmissionStatus.VALIDATED
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))