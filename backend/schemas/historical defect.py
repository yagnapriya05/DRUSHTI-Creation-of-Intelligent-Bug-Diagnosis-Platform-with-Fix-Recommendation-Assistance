from datetime import datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class SourceRepo(str, Enum):
    MOZILLA = "mozilla"
    APACHE = "apache"
    ECLIPSE = "eclipse"


class ChunkType(str, Enum):
    SUMMARY = "summary"
    DESCRIPTION = "description"
    STACK_TRACE = "stack_trace"
    COMMENT = "comment"
    RESOLUTION = "resolution"


class HistoricalDefect(BaseModel):
    defect_id: str
    source_repo: SourceRepo
    title: str
    description: str = ""
    stack_traces: list[str] = Field(default_factory=list)
    comments_summary: str | None = None
    resolution_notes: str | None = None
    status: str | None = None
    resolution: str | None = None
    severity: str | None = None
    component: str | None = None
    product: str | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None


class DefectChunk(BaseModel):
    chunk_id: str
    defect_id: str
    source_repo: SourceRepo
    chunk_type: ChunkType
    text: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
    embedding: list[float] | None = None