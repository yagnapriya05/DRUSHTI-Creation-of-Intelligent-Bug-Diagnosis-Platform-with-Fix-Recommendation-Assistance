import hashlib
import json
import uuid
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from backend.app.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_BYTES, UPLOAD_DIR
from backend.app.database import BugSubmissionRecord, SessionLocal, init_db
from backend.app.processor import normalize_text, separate_narrative_and_trace

app = FastAPI(title="Bug Diagnosis Platform — Submission API", version="0.1.0")


@app.on_event("startup")
def on_startup() -> None:
    init_db()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/bugs", status_code=201)
async def submit_bug(
    title: str = Form(...),
    description: str = Form(""),
    stack_trace: Optional[str] = Form(None),
    raw_logs: Optional[str] = Form(None),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    clean_title = normalize_text(title)
    if not clean_title:
        raise HTTPException(status_code=400, detail="Bug title/summary cannot be empty.")

    narrative, extracted_trace = separate_narrative_and_trace(description, stack_trace)
    cleaned_logs = normalize_text(raw_logs) or None

    # Validate files before saving any to disk
    validated_payloads: list[tuple[str, str, bytes, str]] = []
    for upload in files or []:
        if not upload.filename:
            continue
        safe_name = Path(upload.filename).name
        ext = Path(safe_name).suffix.lower()

        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unsupported file extension '{ext}' for '{safe_name}'. "
                    f"Allowed types: {sorted(ALLOWED_EXTENSIONS)}"
                ),
            )

        content = await upload.read()
        if len(content) == 0:
            raise HTTPException(
                status_code=400,
                detail=f"Uploaded file '{safe_name}' is empty.",
            )
        if len(content) > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"File '{safe_name}' exceeds maximum allowed size of "
                    f"{MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB."
                ),
            )

        validated_payloads.append(
            (safe_name, upload.content_type or "application/octet-stream", content, ext)
        )

    # Require at least some diagnostic context (description, trace, logs, or file)
    if not narrative and not extracted_trace and not cleaned_logs and not validated_payloads:
        raise HTTPException(
            status_code=400,
            detail="Provide a bug description, stack trace, error logs, or an attached log/report file.",
        )

    submission_id = f"sub_{uuid.uuid4().hex[:10]}"
    sub_dir = UPLOAD_DIR / submission_id
    sub_dir.mkdir(parents=True, exist_ok=True)

    attachments_meta = []
    for idx, (safe_name, content_type, content, _ext) in enumerate(validated_payloads, start=1):
        dest_path = sub_dir / safe_name
        dest_path.write_bytes(content)
        sha256_hash = hashlib.sha256(content).hexdigest()
        attachments_meta.append(
            {
                "file_id": f"file_{idx:03d}",
                "filename": safe_name,
                "content_type": content_type,
                "size_bytes": len(content),
                "storage_path": str(dest_path.relative_to(Path.cwd()))
                if dest_path.is_relative_to(Path.cwd())
                else str(dest_path),
                "sha256": sha256_hash,
            }
        )

    has_text = bool(narrative or extracted_trace or cleaned_logs)
    has_files = bool(attachments_meta)
    source_type = "hybrid" if (has_text and has_files) else ("file" if has_files else "paste")

    record = BugSubmissionRecord(
        submission_id=submission_id,
        title=clean_title,
        description=narrative,
        stack_trace=extracted_trace,
        raw_logs=cleaned_logs,
        attachments_json=json.dumps(attachments_meta),
        source_type=source_type,
        status="validated",
    )

    db.add(record)
    db.commit()
    db.refresh(record)

    return record.to_dict()


@app.get("/api/bugs")
def list_bugs(limit: int = 20, db: Session = Depends(get_db)):
    rows = (
        db.query(BugSubmissionRecord)
        .order_by(BugSubmissionRecord.created_at.desc())
        .limit(min(max(limit, 1), 100))
        .all()
    )
    return {"count": len(rows), "items": [r.to_dict() for r in rows]}


@app.get("/api/bugs/{submission_id}")
def get_bug(submission_id: str, db: Session = Depends(get_db)):
    row = (
        db.query(BugSubmissionRecord)
        .filter(BugSubmissionRecord.submission_id == submission_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Submission not found.")
    return row.to_dict()