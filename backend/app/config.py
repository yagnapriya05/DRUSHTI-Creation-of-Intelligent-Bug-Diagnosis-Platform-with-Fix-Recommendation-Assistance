from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "backend" / "storage" / "uploads"
DB_PATH = DATA_DIR / "submissions.db"

ALLOWED_EXTENSIONS = {".txt", ".log", ".json", ".csv", ".md"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)