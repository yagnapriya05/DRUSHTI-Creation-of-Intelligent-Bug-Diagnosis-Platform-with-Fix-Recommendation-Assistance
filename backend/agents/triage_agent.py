import os
from typing import Sequence

from google import genai
from google.genai import types
from schemas import BugSubmission, TriageOutput

DEFAULT_COMPONENTS: list[str] = [
    "auth-service",
    "checkout-api",
    "payment-gateway",
    "order-processor",
    "inventory-service",
    "notification-service",
    "ui-dashboard",
    "reporting-service",
]


def build_triage_system_prompt(components: Sequence[str] = DEFAULT_COMPONENTS) -> str:
    component_lines = "\n".join(f"- {comp}" for comp in components)
    return f"""
You are Drushti's Triage Agent (M2.1). Evaluate incoming bug submissions and return structured triage output.

## 1. Severity Rubric (Technical / System Impact)
- Critical: Data loss, security breach/vulnerability, system outage, or a core workflow completely broken.
- High: Major feature broken or severe performance/functional degradation with limited or painful workarounds.
- Medium: Partial or non-core functionality affected, or a clear, reasonable workaround exists.
- Low: Minor UI/cosmetic issue, typo, or edge-case behavior with minimal impact.

## 2. Priority Rubric (Scheduling Urgency)
Assign priority based on user reach, business/customer impact, release-blocker status, and workarounds:
- P0: Immediate action / release blocker; critical system impact or severe high-visibility outage with no viable workaround.
- P1: Urgent; major impact on active users/key flows, or high-visibility/release-sensitive issue even if technical severity is Moderate or Low.
- P2: Normal scheduling; moderate impact, non-core flow, or available workaround.
- P3: Low urgency; minor impact, edge case, or cosmetic fix suitable for backlog.
Note: Severity measures technical impact; Priority measures scheduling urgency. A Low-severity bug on a high-visibility or release-blocking flow can have higher priority than a Medium-severity edge case.

## 3. Affected Component & Fallback Rules
Choose ONLY from these canonical components:
{component_lines}

- If the description, metadata, or logs do not clearly point to one of the known components, set `affected_component` to "unknown" and set `confidence` below 0.60.
- Calibrate `confidence` (0.0 to 1.0) lower (typically < 0.60) when the report is vague, contradictory, or missing logs/repro steps.

## 4. Evidence-Backed Reasoning Rules
- Write 1 to 3 crisp sentences.
- Cite concrete phrases from the bug report or specific error/log signals as evidence for severity, priority, and affected_component.
""".strip()


def build_triage_user_prompt(submission: BugSubmission) -> str:
    parts = [
        f"Bug ID: {submission.bug_id}",
        f"Title: {submission.title}",
        f"Description: {submission.description or '(none provided)'}",
        f"Environment: {submission.environment or '(not specified)'}",
        f"Metadata: {submission.metadata}",
    ]
    if submission.raw_logs:
        parts.append(f"Raw Logs:\n{submission.raw_logs}")
    if submission.stack_trace:
        parts.append(f"Stack Trace:\n{submission.stack_trace}")
    return "\n\n".join(parts)


def triage_bug(
    submission: BugSubmission,
    components: Sequence[str] = DEFAULT_COMPONENTS,
    model: str = "gemini-2.5-flash",
) -> TriageOutput:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    client = genai.Client(api_key=api_key)
    system_prompt = build_triage_system_prompt(components)
    user_prompt = build_triage_user_prompt(submission)

    response = client.models.generate_content(
        model=model,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=TriageOutput,
        ),
    )

    if response.parsed is not None:
        return response.parsed

    return TriageOutput.model_validate_json(response.text)