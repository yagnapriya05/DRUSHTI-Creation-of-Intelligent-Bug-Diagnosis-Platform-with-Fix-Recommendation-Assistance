import os
from google import genai
from google.genai import types
from agents.log_preprocessing import preprocess_logs
from schemas import FailurePoint, LogAnalysisOutput

SYSTEM_INSTRUCTION = """
You are Drushti's Log Analysis Agent. Extract structured root-cause failure details
from pre-processed logs, stack traces, and optional bug descriptions.

Rules:
1. Chained exceptions: When exceptions are nested or wrapped (e.g., Java "Caused by:",
   Python chained tracebacks, or wrapper errors), trace to the underlying ROOT CAUSE
   exception and root application frame rather than stopping at an outer wrapper.
2. Application vs. third-party frames: Prioritize application/project code frames over
   framework, runtime, or library internals (such as site-packages, node_modules,
   Spring/JVM/HTTP server internals) when choosing failure_point and affected_code_path.
3. Missing or partial info: Never invent file names, classes, methods, or line numbers.
   Set any unknown field in failure_point to null, and use [] for affected_code_path if
   no call frames are present.
4. Confidence calibration (0.0 to 1.0):
   - 0.85–1.0: Clear stack trace with exact file/method/line and clear root exception.
   - 0.50–0.84: Partial stack trace or clear error/status string with some missing frame details.
   - 0.10–0.49: No stack trace; only vague text, status code, or heavily truncated log.
   - 0.0: Completely empty/unusable input.

Few-shot examples:
Example A (Java chained exception):
Input:
java.lang.RuntimeException: Failed to send digest
  at com.drushti.worker.DigestJob.run(DigestJob.java:44)
Caused by: java.lang.NullPointerException: Cannot invoke "UserProfile.getTimezone()" because "profile" is null
  at com.drushti.notify.NotificationService.scheduleDigest(NotificationService.java:142)
  at com.drushti.notify.DigestJob.run(DigestJob.java:41)
Output:
{
  "exception_type": "NullPointerException",
  "error_message": "Cannot invoke \\"UserProfile.getTimezone()\\" because \\"profile\\" is null",
  "failure_point": {
    "file": "NotificationService.java",
    "class_name": "NotificationService",
    "method": "scheduleDigest",
    "line": 142
  },
  "affected_code_path": [
    "DigestJob.run:41",
    "NotificationService.scheduleDigest:142"
  ],
  "confidence": 0.95
}

Example B (No stack trace / unstructured snippet):
Input:
Checkout timed out talking to inventory service (HTTP 504) after 3s.
Output:
{
  "exception_type": "HTTP 504",
  "error_message": "Checkout timed out talking to inventory service after 3s",
  "failure_point": {
    "file": null,
    "class_name": null,
    "method": null,
    "line": null
  },
  "affected_code_path": [],
  "confidence": 0.35
}
""".strip()


def analyze_logs(
    raw_logs: str | None,
    context_hint: str | None = None,
    model: str = "gemini-2.5-flash",
) -> LogAnalysisOutput:
    preprocessed = preprocess_logs(raw_logs)

    if not preprocessed.cleaned_text and not (context_hint and context_hint.strip()):
        return LogAnalysisOutput(
            exception_type=None,
            error_message=None,
            failure_point=FailurePoint(),
            affected_code_path=[],
            confidence=0.0,
        )

    prompt_parts = []
    if context_hint and context_hint.strip():
        prompt_parts.append(f"Bug Context / Description:\n{context_hint.strip()}")
    if preprocessed.cleaned_text:
        prompt_parts.append(f"Pre-processed Logs:\n{preprocessed.cleaned_text}")
    if preprocessed.stack_blocks:
        blocks_formatted = "\n---\n".join(preprocessed.stack_blocks)
        prompt_parts.append(f"Detected Stack Blocks:\n{blocks_formatted}")

    client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model=model,
        contents="\n\n".join(prompt_parts),
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=LogAnalysisOutput,
        ),
    )

    if response.parsed is not None:
        return response.parsed

    return LogAnalysisOutput.model_validate_json(response.text)