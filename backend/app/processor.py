import re

# Matches ANSI color/escape sequences (e.g., \x1b[31m)
ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
# Matches non-printable control chars except \n (0x0A) and \t (0x09)
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")

# Common stack frame / exception line patterns across Python, JS/Node, Java/JVM, Go
STACK_LINE_RE = re.compile(
    r"^\s*(?:"
    r"at\s+[\w.$<>-]+\s*\([^)]*\)|"          # JS/Java/C# 'at ... (...)'
    r"File\s+\".*?\",\s+line\s+\d+.*|"        # Python 'File "...", line N'
    r"Traceback\s+\(most recent call last\):|"
    r"(?:[\w.]+\.)*(?:Exception|Error|Throwable|Panic)(?::.*)?$"
    r")"
)


def normalize_text(raw: str | None) -> str:
    """Normalize line endings and strip ANSI codes & unsafe control characters."""
    if not raw:
        return ""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = ANSI_ESCAPE_RE.sub("", text)
    text = CONTROL_CHARS_RE.sub("", text)
    return text.strip()


def separate_narrative_and_trace(
    description: str,
    stack_trace: str | None = None,
) -> tuple[str, str | None]:
    """
    If stack_trace is explicitly provided, clean both fields.
    If stack_trace is empty, extract detected stack trace lines from description
    so narrative text and trace blocks are cleanly separated.
    """
    clean_desc = normalize_text(description)
    clean_trace = normalize_text(stack_trace)

    if clean_trace:
        return clean_desc, clean_trace

    narrative_lines: list[str] = []
    trace_lines: list[str] = []

    for line in clean_desc.splitlines():
        if STACK_LINE_RE.match(line):
            trace_lines.append(line)
        else:
            narrative_lines.append(line)

    extracted_trace = "\n".join(trace_lines).strip() or None
    cleaned_narrative = "\n".join(narrative_lines).strip()

    # Fallback: if everything looked like a trace, keep original description as narrative
    if not cleaned_narrative and clean_desc:
        cleaned_narrative = clean_desc

    return cleaned_narrative, extracted_trace