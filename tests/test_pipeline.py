from backend.orchestrator import run_diagnosis_pipeline


def test_pipeline_with_logs_and_mock_retriever():
    def fake_retriever(query: str, component: str | None, top_k: int):
        return [
            {
                "defect_id": "bug_101",
                "component": "auth-service",
                "summary": "NullPointerException during session token refresh",
                "resolution_summary": "Added null check on refresh token before trim().",
                "similarity_score": 0.91,
            }
        ]

    bug = {
        "submission_id": "sub_test_001",
        "title": "NPE in TokenManager.refresh",
        "description": "Throws NPE on session refresh",
        "component": "auth-service",
        "artifacts": {
            "stack_traces": [],
            "log_excerpt": "java.lang.NullPointerException at TokenManager.refresh(TokenManager.java:84)",
        },
    }

    result = run_diagnosis_pipeline(bug, retriever_fn=fake_retriever, top_k=3)
    assert result["submission_id"] == "sub_test_001"
    assert result["log_analysis"]["status"] != "skipped_no_logs"
    assert "triage" in result and "root_cause" in result and "duplicate_detection" in result and "remediation" in result


def test_pipeline_without_logs_handles_missing_logs():
    bug = {
        "submission_id": "sub_test_002",
        "title": "UI button misaligned on narrow screen",
        "description": "Submit button wraps awkwardly at 360px width",
        "component": "frontend-ui",
    }

    result = run_diagnosis_pipeline(bug, retriever_fn=None, top_k=3)
    assert result["log_analysis"]["status"] == "skipped_no_logs"