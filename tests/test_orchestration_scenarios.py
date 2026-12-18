import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = ROOT_DIR / "backend" / "schemas"
for path in (SCHEMAS_DIR, ROOT_DIR):
    path_str = str(path)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)

from schemas import BugSubmission, TriageOutput
from backend import orchestrator


async def run_all_tests() -> None:
    # 1. Normal submission with description + stack trace
    sub_full = BugSubmission(
        bug_id="BUG-101",
        title="Payment fails with timeout",
        description="Users see a 504 error when confirming order payment.",
        stack_trace=(
            "Traceback (most recent call last):\n"
            '  File "checkout.py", line 44, in submit_order\n'
            "    charge_card(order)\n"
            '  File "payment_gateway.py", line 91, in charge_card\n'
            "    raise TimeoutError('Gateway timed out after 15s')\n"
            "TimeoutError: Gateway timed out after 15s"
        ),
        environment="prod",
    )
    ctx_full = await orchestrator.process_bug_submission(sub_full)
    assert ctx_full.bug_id == "BUG-101"
    assert ctx_full.orchestration_status.triage.status == "success"
    assert ctx_full.orchestration_status.log_analysis.status == "success"
    assert ctx_full.orchestration_status.overall_status == "completed"
    assert ctx_full.triage is not None
    assert ctx_full.log_analysis is not None
    print("[PASS] Case 1: Full bug (description + stack trace)")

    # 2. Missing logs (description only)
    sub_no_logs = BugSubmission(
        bug_id="BUG-102",
        title="Profile avatar looks slightly misaligned on mobile",
        description="On small screens, the user avatar is 2px off-center in the header.",
        raw_logs=None,
        stack_trace=None,
        environment="staging",
    )
    ctx_no_logs = await orchestrator.process_bug_submission(sub_no_logs)
    assert ctx_no_logs.orchestration_status.triage.status == "success"
    assert ctx_no_logs.orchestration_status.log_analysis.status == "skipped"
    assert ctx_no_logs.log_analysis is None
    assert ctx_no_logs.orchestration_status.overall_status == "completed"
    print("[PASS] Case 2: Missing logs -> log_analysis skipped, triage completed")

    # 3. Isolated failure in one agent (e.g., Log Analysis times out / fails)
    def broken_log_agent(_payload: str):
        raise TimeoutError("Simulated upstream LLM timeout")

    def healthy_triage_agent(_payload: dict) -> TriageOutput:
        return TriageOutput(
            severity="High",
            priority="P1",
            affected_component="auth-service",
            confidence=0.88,
            reasoning="Token refresh fails repeatedly in production, blocking active sessions.",
        )

    sub_partial = BugSubmission(
        bug_id="BUG-103",
        title="Session refresh returns 401",
        description="Users are logged out randomly every 10 minutes.",
        raw_logs="2026-11-29 ERROR auth_service.py:120 Token expired prematurely",
    )

    with (
        patch.object(orchestrator, "triage_bug", side_effect=healthy_triage_agent),
        patch.object(orchestrator, "analyze_logs", side_effect=broken_log_agent),
        patch.object(orchestrator, "_repair_schema_sync", side_effect=RuntimeError("No repair")),
    ):
        ctx_partial = await orchestrator.process_bug_submission(sub_partial)

    assert ctx_partial.orchestration_status.triage.status == "success"
    assert ctx_partial.orchestration_status.log_analysis.status == "failed"
    assert ctx_partial.orchestration_status.log_analysis.error_note is not None
    assert ctx_partial.orchestration_status.overall_status == "partial_success"
    assert ctx_partial.triage is not None
    assert ctx_partial.log_analysis is None
    print("[PASS] Case 3: Isolated agent failure -> partial_success without pipeline crash")


def test_orchestration_scenarios() -> None:
    asyncio.run(run_all_tests())


if __name__ == "__main__":
    asyncio.run(run_all_tests())