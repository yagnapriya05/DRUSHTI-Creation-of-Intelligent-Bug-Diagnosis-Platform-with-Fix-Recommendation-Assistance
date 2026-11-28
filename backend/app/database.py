import json
from datetime import datetime, timezone
from sqlalchemy import DateTime, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from backend.app.config import DB_PATH

DATABASE_URL = f"sqlite:///{DB_PATH}"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


class BugSubmissionRecord(Base):
    __tablename__ = "submitted_bug_reports"

    submission_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    stack_trace: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_logs: Mapped[str | None] = mapped_column(Text, nullable=True)
    attachments_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="paste")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="validated")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    def to_dict(self) -> dict:
        return {
            "submission_id": self.submission_id,
            "title": self.title,
            "description": self.description,
            "stack_trace": self.stack_trace,
            "raw_logs": self.raw_logs,
            "attachments": json.loads(self.attachments_json or "[]"),
            "source_type": self.source_type,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
        }


def init_db() -> None:
    Base.metadata.create_all(bind=engine)