const API_BASE = "http://127.0.0.1:8000";

const state = {
  submissions: [],
  kbEntries: [],
  activeSubmission: null,
  analytics: null,
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function normalizeViewKey(raw) {
  const val = String(raw || "").trim();
  if (!val) return "submit-view";
  if (val.endsWith("-view")) return val;
  const map = {
    submit: "submit-view",
    "submit-bug": "submit-view",
    findings: "findings-view",
    diagnosis: "findings-view",
    analytics: "analytics-view",
    "pattern-analytics": "analytics-view",
    kb: "kb-view",
    "kb-growth": "kb-view",
  };
  return map[val.toLowerCase()] || val;
}

function switchTab(targetName) {
  const targetView = normalizeViewKey(targetName);

  document.querySelectorAll("[data-view], .nav-btn, .tab-btn").forEach((btn) => {
    const rawKey = btn.getAttribute("data-view") || btn.dataset?.target || "";
    const isMatch = normalizeViewKey(rawKey) === targetView;
    btn.classList.toggle("active", isMatch);
    btn.setAttribute("aria-selected", isMatch ? "true" : "false");
  });

  document.querySelectorAll(".view").forEach((sec) => {
    const isMatch = normalizeViewKey(sec.id) === targetView;
    sec.classList.toggle("active", isMatch);
    sec.style.display = isMatch ? "" : "none";
  });

  if (targetView === "analytics-view") {
    loadAndRenderAnalytics();
  } else if (targetView === "kb-view") {
    renderKbEntries();
  }
}

function buildMockRecord(formData) {
  const title = String(formData.get("title") || "Simulated Bug Report").trim();
  const description = String(
    formData.get("description") || "Simulated bug description."
  ).trim();
  const component =
    String(formData.get("component") || "auth-service").trim() || "auth-service";
  const severity =
    String(formData.get("severity_hint") || "High").trim() || "High";
  const submissionId = `mock_${Date.now().toString(36)}`;

  const diagnosis = {
    submission_id: submissionId,
    status: "completed (demo)",
    bug_summary: {
      title,
      description,
      environment: {
        component,
        os: String(formData.get("env_os") || ""),
        runtime: String(formData.get("env_runtime") || ""),
      },
    },
    triage: {
      severity,
      priority: severity === "Critical" ? "P1" : "P2",
      affected_component: { primary: component },
      reasoning:
        "Mock triage generated while Demo Mode is enabled. Uncheck Demo Mode for live agents.",
    },
    log_analysis: {
      exception_type: "RuntimeException",
      error_message: "Simulated error stream output in Demo Mode.",
      error_patterns: ["DEMO_MODE_MOCK"],
    },
    root_cause: {
      hypotheses: [
        {
          title: "Simulated Root Cause Hypothesis",
          reasoning:
            "Enable live backend mode to run RAG retrieval and Root Cause Agent.",
        },
      ],
    },
    duplicate_detection: {
      duplicate_status: "Unique / New",
      similarity_score: 0.15,
    },
    remediation: {
      recommendations: [
        {
          title: "Run Live Backend Pipeline",
          action_steps: [
            "Uncheck Demo Mode (Mock Pipeline) in the top bar",
            "Ensure FastAPI is running on http://127.0.0.1:8000",
          ],
        },
      ],
    },
  };

  return {
    submission_id: submissionId,
    status: "completed (demo)",
    title,
    description,
    component,
    ecosystem: "platform",
    created_at: new Date().toISOString(),
    diagnosis,
  };
}

function renderRecentSubmissions(items) {
  state.submissions = Array.isArray(items) ? items : [];
  const container = document.getElementById("submissionHistoryList");
  if (!container) return;

  if (!state.submissions.length) {
    container.innerHTML = `<p class="muted">No submissions yet. Submit a bug report to run the pipeline.</p>`;
    return;
  }

  container.innerHTML = state.submissions
    .map((item) => {
      const id = item.submission_id || item.diagnosis?.submission_id || "unknown";
      const title =
        item.title || item.diagnosis?.bug_summary?.title || "Untitled Bug";
      const status = item.status || item.diagnosis?.status || "completed";
      return `
        <div class="submission-item" data-id="${escapeHtml(id)}" style="cursor:pointer; padding:10px; border-bottom:1px solid rgba(255,255,255,0.1);">
          <div><strong>${escapeHtml(title)}</strong></div>
          <div style="font-size:12px; opacity:0.8;">ID: ${escapeHtml(id)} · Status: ${escapeHtml(status)}</div>
        </div>
      `;
    })
    .join("");

  container.querySelectorAll(".submission-item").forEach((el) => {
    el.addEventListener("click", () => {
      const subId = el.getAttribute("data-id");
      const found = state.submissions.find(
        (s) => (s.submission_id || s.diagnosis?.submission_id) === subId
      );
      if (found) {
        renderDiagnosisReport(found);
        switchTab("findings-view");
      }
    });
  });
}

function renderDiagnosisReport(record) {
  state.activeSubmission = record;
  const diag =
    record?.diagnosis && typeof record.diagnosis === "object"
      ? record.diagnosis
      : record || {};
  const triage = diag.triage || {};
  const logAnalysis = diag.log_analysis || {};
  const rootCause = diag.root_cause || {};
  const dup = diag.duplicate_detection || {};
  const remediation = diag.remediation || {};

  const subId = record?.submission_id || diag.submission_id || "";
  const title = diag.bug_summary?.title || record?.title || "Diagnosis Report";
  const description = diag.bug_summary?.description || record?.description || "";
  const status = diag.status || record?.status || "completed";

  const setText = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };

  setText("dispSubmissionId", subId);
  setText("dispTitle", title);
  setText("dispDescription", description);
  setText(
    "dispRawLogs",
    record?.raw_logs ||
      record?.stack_trace ||
      diag.bug_summary?.log_excerpt ||
      "No raw logs attached."
  );

  const badgeEl = document.getElementById("overallStatusBadge");
  if (badgeEl) {
    badgeEl.innerHTML = `<span class="badge badge-agent">${escapeHtml(status)}</span>`;
  }

  const triageEl = document.getElementById("triageContent");
  if (triageEl) {
    const comp =
      typeof triage.affected_component === "object"
        ? triage.affected_component?.primary || "unknown"
        : triage.affected_component || "unknown";
    triageEl.innerHTML = `
      <p><strong>Severity:</strong> ${escapeHtml(triage.severity ?? "N/A")} · <strong>Priority:</strong> ${escapeHtml(triage.priority ?? "N/A")} · <strong>Component:</strong> ${escapeHtml(comp)}</p>
      <p>${escapeHtml(triage.reasoning || "")}</p>
    `;
  }

  const logEl = document.getElementById("logAnalysisContent");
  if (logEl) {
    const patterns = Array.isArray(logAnalysis.error_patterns)
      ? logAnalysis.error_patterns.join(", ")
      : "";
    logEl.innerHTML = `
      <p><strong>Exception:</strong> ${escapeHtml(logAnalysis.exception_type || "None")} · <strong>Message:</strong> ${escapeHtml(logAnalysis.error_message || "")}</p>
      ${patterns ? `<p><strong>Patterns:</strong> ${escapeHtml(patterns)}</p>` : ""}
    `;
  }

  const rcEl = document.getElementById("rootCauseContent");
  if (rcEl) {
    const hyps = Array.isArray(rootCause.hypotheses) ? rootCause.hypotheses : [];
    rcEl.innerHTML = hyps.length
      ? hyps
          .map(
            (h) => `
          <div class="finding-card" style="margin-bottom:8px;">
            <strong>${escapeHtml(h.title || h.hypothesis || "Hypothesis")}</strong>
            <p>${escapeHtml(h.reasoning || h.description || "")}</p>
          </div>
        `
          )
          .join("")
      : `<p>${escapeHtml(rootCause.evidence_summary || rootCause.summary || "No root cause hypotheses returned.")}</p>`;
  }

  const dupEl = document.getElementById("duplicateContent");
  if (dupEl) {
    const dupStatus =
      dup.duplicate_status ||
      dup.status ||
      (dup.is_duplicate ? "Potential Duplicate" : "Unique / New");
    const simScore =
      dup.similarity_score != null ? ` (Similarity: ${dup.similarity_score})` : "";
    dupEl.innerHTML = `<p><strong>Status:</strong> ${escapeHtml(dupStatus)}${escapeHtml(simScore)}</p>`;
  }

  const remEl = document.getElementById("remediationContent");
  if (remEl) {
    const recs = Array.isArray(remediation.recommendations)
      ? remediation.recommendations
      : Array.isArray(remediation.steps)
      ? remediation.steps.map((s, idx) => ({
          title: `Step ${idx + 1}`,
          action_steps: [s],
        }))
      : [];
    remEl.innerHTML = recs.length
      ? recs
          .map((r) => {
            const steps = Array.isArray(r.action_steps)
              ? r.action_steps.join("; ")
              : r.description || "";
            return `
              <div class="finding-card" style="margin-bottom:8px;">
                <strong>${escapeHtml(r.title || "Recommendation")}</strong>
                <p>${escapeHtml(steps)}</p>
              </div>
            `;
          })
          .join("")
      : `<p>${escapeHtml(remediation.summary || "No remediation steps returned.")}</p>`;
  }
}

function buildAnalyticsFromState(componentFilter, severityFilter) {
  const filtered = state.submissions.filter((item) => {
    const diag = item?.diagnosis || item || {};
    const rawComp = diag.triage?.affected_component;
    const comp = String(
      (typeof rawComp === "object" ? rawComp?.primary : rawComp) ||
        item.component ||
        "unknown"
    ).toLowerCase();
    const sev = String(diag.triage?.severity || "Medium").toLowerCase();

    if (componentFilter && componentFilter !== "ALL" && comp !== componentFilter.toLowerCase()) {
      return false;
    }
    if (severityFilter && severityFilter !== "ALL" && sev !== severityFilter.toLowerCase()) {
      return false;
    }
    return true;
  });

  const bySeverity = { Critical: 0, High: 0, Medium: 0, Low: 0 };
  const byComponent = {};
  const byException = {};
  const byRootCause = {};
  let dupCount = 0;

  for (const item of filtered) {
    const diag = item?.diagnosis || item || {};
    const sev = diag.triage?.severity || "Medium";
    bySeverity[sev] = (bySeverity[sev] || 0) + 1;

    const rawComp = diag.triage?.affected_component;
    const comp =
      (typeof rawComp === "object" ? rawComp?.primary : rawComp) ||
      item.component ||
      "unknown";
    byComponent[comp] = (byComponent[comp] || 0) + 1;

    const exc = diag.log_analysis?.exception_type || "UnknownException";
    byException[exc] = (byException[exc] || 0) + 1;

    const rc =
      diag.root_cause?.hypotheses?.[0]?.title ||
      diag.root_cause?.category ||
      "Unclassified";
    byRootCause[rc] = (byRootCause[rc] || 0) + 1;

    if (diag.duplicate_detection?.is_duplicate) dupCount += 1;
  }

  const total = filtered.length;
  return {
    summary_metrics: {
      total_bugs_analyzed: total,
      duplicate_rate: total ? dupCount / total : 0,
      median_resolution_hours: total ? 24 : 0,
    },
    distributions: {
      by_severity: bySeverity,
      by_priority: { P1: 0, P2: 0, P3: 0, P4: 0 },
      by_component: Object.entries(byComponent).map(([component, count]) => ({
        component,
        count,
        critical_high_count: count,
      })),
      by_exception_type: Object.entries(byException).map(([exception_type, count]) => ({
        exception_type,
        count,
      })),
      by_root_cause: Object.entries(byRootCause).map(([category, count]) => ({
        category,
        count,
        common_remediation_summary: "Inspect stack frames and add defensive validation.",
      })),
    },
    semantic_clusters: [],
    time_series: [],
  };
}

function renderAnalyticsDashboard(data) {
  state.analytics = data;
  if (window.DrushtiAnalyticsCharts && typeof window.DrushtiAnalyticsCharts.render === "function") {
    window.DrushtiAnalyticsCharts.render(data);
    return;
  }

  const sm = data?.summary_metrics || {};
  const kpiEl = document.getElementById("analyticsKpis");
  if (kpiEl) {
    kpiEl.innerHTML = `
      <div class="card kpi-card"><span class="muted">Total Bugs</span><strong>${escapeHtml(sm.total_bugs_analyzed ?? 0)}</strong></div>
      <div class="card kpi-card"><span class="muted">Duplicate Rate</span><strong>${escapeHtml(Math.round((sm.duplicate_rate ?? 0) * 100))}%</strong></div>
      <div class="card kpi-card"><span class="muted">Median Resolution</span><strong>${escapeHtml(sm.median_resolution_hours ?? 0)}h</strong></div>
    `;
  }
}

async function loadAndRenderAnalytics() {
  const component = document.getElementById("filterComponent")?.value || "ALL";
  const severity = document.getElementById("filterSeverity")?.value || "ALL";
  const ecosystem = document.getElementById("filterEcosystem")?.value || "ALL";

  const params = new URLSearchParams({
    component: component === "ALL" ? "all" : component,
    severity: severity === "ALL" ? "all" : severity,
    ecosystem: ecosystem === "ALL" ? "all" : ecosystem,
  });

  try {
    const res = await fetch(`${API_BASE}/api/analytics?${params.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderAnalyticsDashboard(data);
  } catch (_) {
    renderAnalyticsDashboard(buildAnalyticsFromState(component, severity));
  }
}

function renderKbEntries() {
  const kbEl = document.getElementById("kbEntriesList");
  if (!kbEl) return;

  if (!state.kbEntries.length) {
    kbEl.innerHTML = `<p class="muted">No approved Knowledge Base entries yet.</p>`;
    return;
  }

  kbEl.innerHTML = state.kbEntries
    .map(
      (e) => `
      <div style="padding:8px 10px; border-bottom:1px solid rgba(255,255,255,0.1);">
        <strong>${escapeHtml(e.defect_id || "KB-ENTRY")}</strong> — ${escapeHtml(e.component || "")} (${escapeHtml(e.status || "FIXED")})
        <p style="margin:4px 0;">${escapeHtml(e.confirmed_fix || e.root_cause || "")}</p>
      </div>
    `
    )
    .join("");
}

function buildBugFormData() {
  const formData = new FormData();
  const val = (id) => (document.getElementById(id)?.value ?? "").trim();

  formData.append("title", val("bugTitle"));
  formData.append("description", val("bugDescription"));
  formData.append("component", val("componentHint"));
  formData.append("severity_hint", val("severityHint"));
  formData.append("env_os", val("envOs"));
  formData.append("env_runtime", val("envRuntime"));
  formData.append("stack_trace", document.getElementById("stackTraceInput")?.value ?? "");
  const logs = document.getElementById("errorLogsInput")?.value ?? "";
  formData.append("logs", logs);
  formData.append("raw_logs", logs);

  const fileInput = document.getElementById("logFileInput");
  if (fileInput?.files?.length) {
    for (const file of fileInput.files) {
      formData.append("log_file", file);
      formData.append("uploaded_files", file);
    }
  }
  return formData;
}

async function submitBugToBackend(formData) {
  const endpoints = [`${API_BASE}/api/submissions`, `${API_BASE}/api/bugs`];
  let lastError = null;

  for (const url of endpoints) {
    try {
      const response = await fetch(url, { method: "POST", body: formData });
      if (response.ok) return await response.json();
      const errText = await response.text();
      if (response.status !== 404 && response.status !== 405) {
        throw new Error(`API error (${response.status}): ${errText}`);
      }
      lastError = new Error(`Endpoint ${url} returned ${response.status}: ${errText}`);
    } catch (err) {
      lastError = err;
    }
  }
  throw lastError || new Error("Failed to reach backend API.");
}

async function fetchRecentSubmissions() {
  for (const url of [
    `${API_BASE}/api/submissions?limit=15`,
    `${API_BASE}/api/bugs?limit=15`,
  ]) {
    try {
      const res = await fetch(url);
      if (!res.ok) continue;
      const data = await res.json();
      const items = Array.isArray(data) ? data : data.items || [];
      renderRecentSubmissions(items);
      return;
    } catch (_) {
      // Backend may be offline during initial load
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-view], .nav-btn, .tab-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      const key = btn.getAttribute("data-view") || btn.dataset?.target;
      if (key) {
        e.preventDefault();
        switchTab(key);
      }
    });
  });

  const applyFiltersBtn = document.getElementById("applyAnalyticsFilterBtn");
  if (applyFiltersBtn) {
    applyFiltersBtn.addEventListener("click", (e) => {
      e.preventDefault();
      loadAndRenderAnalytics();
    });
  }

  const loadSampleBtn = document.getElementById("loadSampleBtn");
  if (loadSampleBtn) {
    loadSampleBtn.addEventListener("click", () => {
      document.getElementById("bugTitle").value =
        "NullPointerException during session refresh in auth-service";
      document.getElementById("componentHint").value = "auth-service";
      document.getElementById("severityHint").value = "High";
      document.getElementById("envOs").value = "Linux x86_64";
      document.getElementById("envRuntime").value = "Java 21.0.2 / App 2.4.1";
      document.getElementById("bugDescription").value =
        "POST /api/v1/auth/refresh returns 500 instead of 401 when refreshToken is empty.";
      document.getElementById("stackTraceInput").value =
        'java.lang.NullPointerException: Cannot invoke "String.trim()" because "refreshToken" is null\n    at com.example.auth.TokenManager.refresh(TokenManager.java:84)';
      document.getElementById("errorLogsInput").value =
        "2026-12-18T08:14:02Z ERROR [auth-service] AUTH_401_NULL refreshToken missing";
    });
  }

  const loadNoLogSampleBtn = document.getElementById("loadNoLogSampleBtn");
  if (loadNoLogSampleBtn) {
    loadNoLogSampleBtn.addEventListener("click", () => {
      document.getElementById("bugTitle").value =
        "Vector search returns stale top-k results after KB upsert";
      document.getElementById("componentHint").value = "vector-search";
      document.getElementById("bugDescription").value =
        "Newly promoted KB records take several minutes to appear in similarity queries.";
      document.getElementById("stackTraceInput").value = "";
      document.getElementById("errorLogsInput").value = "";
    });
  }

  const form = document.getElementById("bugSubmissionForm");
  const demoToggle = document.getElementById("demoModeToggle");

  if (form) {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();

      const formData = buildBugFormData();
      const title = String(formData.get("title") || "").trim();
      const description = String(formData.get("description") || "").trim();
      const titleErr = document.getElementById("err-bugTitle");
      const descErr = document.getElementById("err-bugDescription");
      if (titleErr) titleErr.textContent = title ? "" : "Title is required.";
      if (descErr) descErr.textContent = description ? "" : "Description is required.";

      if (!title || !description) return;

      const submitBtn = document.getElementById("submitBtn");
      const originalText = submitBtn ? submitBtn.textContent : "";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Diagnosing...";
      }

      try {
        const record =
          demoToggle && demoToggle.checked
            ? buildMockRecord(formData)
            : await submitBugToBackend(formData);

        const recId = record.submission_id || record.diagnosis?.submission_id;
        state.submissions = [
          record,
          ...state.submissions.filter(
            (s) => (s.submission_id || s.diagnosis?.submission_id) !== recId
          ),
        ];

        renderRecentSubmissions(state.submissions);
        renderDiagnosisReport(record);
        switchTab("findings-view");
      } catch (err) {
        console.error(err);
        alert(err.message || "Failed to submit bug to backend.");
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = originalText || "Run Multi-Agent Diagnosis";
        }
      }
    });
  }

  const kbForm = document.getElementById("kbGrowthForm");
  if (kbForm) {
    kbForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const entry = {
        defect_id: document.getElementById("kbBugId")?.value.trim() || "KB-NEW",
        component: document.getElementById("kbComponent")?.value.trim() || "general",
        root_cause: document.getElementById("kbRootCause")?.value.trim() || "",
        confirmed_fix: document.getElementById("kbConfirmedFix")?.value.trim() || "",
        approver: document.getElementById("kbApprover")?.value.trim() || "",
        status: document.getElementById("kbResolutionStatus")?.value || "FIXED",
      };
      state.kbEntries.unshift(entry);
      renderKbEntries();
      const banner = document.getElementById("kbFeedbackBanner");
      if (banner) {
        banner.textContent = `Promoted ${entry.defect_id} to local KB preview.`;
        banner.classList.remove("hidden");
      }
    });
  }

  renderRecentSubmissions(state.submissions);
  renderKbEntries();
  fetchRecentSubmissions();
  loadAndRenderAnalytics();
});