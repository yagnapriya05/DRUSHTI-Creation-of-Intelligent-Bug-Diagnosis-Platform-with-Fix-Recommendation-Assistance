from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)


def test_empty_title_rejected():
    res = client.post("/api/bugs", data={"title": "   ", "description": "test"})
    assert res.status_code == 400


def test_ansi_stripped_and_trace_separated():
    res = client.post(
        "/api/bugs",
        data={
            "title": "Crash on startup",
            "description": (
                "App crashed right after launch.\n"
                "\x1b[31mTraceback (most recent call last):\x1b[0m\n"
                '  File "app.py", line 12, in main\n'
                "ValueError: bad config"
            ),
            "raw_logs": "\x1b[33m2026-11-28 WARN boot - retrying\x1b[0m",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert "\x1b[" not in body["description"]
    assert "\x1b[" not in (body["stack_trace"] or "")
    assert "\x1b[" not in (body["raw_logs"] or "")
    assert "ValueError: bad config" in (body["stack_trace"] or "")
    assert "App crashed right after launch." in body["description"]


def test_invalid_file_extension_rejected():
    res = client.post(
        "/api/bugs",
        data={"title": "Bad file test", "description": "Testing upload"},
        files=[("files", ("malware.exe", b"MZ...", "application/octet-stream"))],
    )
    assert res.status_code == 400