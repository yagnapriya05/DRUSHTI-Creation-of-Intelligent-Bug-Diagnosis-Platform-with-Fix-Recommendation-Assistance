import os
import requests
import streamlit as st

API_BASE_URL = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="Bug Submission — Drushti", layout="wide")
st.title("Bug Report Submission Module (M1.3)")
st.caption("Submit bug summaries, paste stack traces or error logs, and attach diagnostic files.")

with st.form("bug_submission_form", clear_on_submit=False):
    title = st.text_input(
        "Bug Summary / Title *",
        placeholder="e.g., NullPointerException when refreshing expired auth token",
    )
    description = st.text_area(
        "Bug Description & Reproduction Steps",
        height=120,
        placeholder="Describe what happened, expected behavior, and steps to reproduce...",
    )

    col1, col2 = st.columns(2)
    with col1:
        stack_trace = st.text_area(
            "Direct Paste: Stack Trace",
            height=180,
            placeholder="Paste full exception / stack trace here...",
        )
    with col2:
        raw_logs = st.text_area(
            "Direct Paste: Error / Application Logs",
            height=180,
            placeholder="Paste relevant log lines here (ANSI colors will be cleaned automatically)...",
        )

    uploaded_files = st.file_uploader(
        "Upload Log / Report Files (.txt, .log, .json, .csv, .md)",
        type=["txt", "log", "json", "csv", "md"],
        accept_multiple_files=True,
    )

    submitted = st.form_submit_button("Submit Bug Report", type="primary")

if submitted:
    form_data = {
        "title": title,
        "description": description,
        "stack_trace": stack_trace,
        "raw_logs": raw_logs,
    }
    multipart_files = [
        ("files", (f.name, f.getvalue(), f.type or "application/octet-stream"))
        for f in (uploaded_files or [])
    ]

    try:
        resp = requests.post(
            f"{API_BASE_URL}/api/bugs",
            data=form_data,
            files=multipart_files,
            timeout=30,
        )
        if resp.status_code in (200, 201):
            result = resp.json()
            st.success(f"Bug submitted! ID: `{result['submission_id']}` (Status: `{result['status']}`)")
            st.json(result)
        else:
            detail = resp.json().get("detail", resp.text)
            st.error(f"Validation / Submission Error ({resp.status_code}): {detail}")
    except requests.RequestException as exc:
        st.error(f"Could not reach backend API at {API_BASE_URL}: {exc}")

st.divider()
st.subheader("Recent Stored Submissions")
try:
    list_resp = requests.get(f"{API_BASE_URL}/api/bugs?limit=10", timeout=10)
    if list_resp.status_code == 200:
        items = list_resp.json().get("items", [])
        if not items:
            st.info("No bug reports submitted yet.")
        for item in items:
            with st.expander(f"[{item['submission_id']}] {item['title']} — ({item['source_type']})"):
                st.write("**Description:**", item["description"] or "_None_")
                if item["stack_trace"]:
                    st.code(item["stack_trace"], language="text")
                if item["raw_logs"]:
                    st.code(item["raw_logs"], language="log")
                if item["attachments"]:
                    st.write("**Attachments:**", item["attachments"])
except requests.RequestException:
    st.warning("Backend API is not running yet. Start FastAPI first.")