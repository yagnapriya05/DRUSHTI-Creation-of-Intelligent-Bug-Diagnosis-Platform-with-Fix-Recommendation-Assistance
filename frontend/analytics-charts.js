(() => {
  const charts = {};

  const PALETTE = {
    critical: "#ef4444",
    high: "#f97316",
    medium: "#eab308",
    low: "#22c55e",
    blue: "#3b82f6",
    cyan: "#38bdf8",
    purple: "#8b5cf6",
    grid: "rgba(148, 163, 184, 0.16)",
    tick: "#cbd5e1",
  };

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function destroyChart(key) {
    if (charts[key]) {
      charts[key].destroy();
      delete charts[key];
    }
  }

  function mountCanvas(container, canvasId, heightPx = 220) {
    container.innerHTML = `<div style="position:relative;height:${heightPx}px;width:100%;"><canvas id="${canvasId}"></canvas></div>`;
    return document.getElementById(canvasId);
  }

  function baseOptions(extra = {}) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: PALETTE.tick, boxWidth: 12 } },
      },
      scales: extra.indexAxis
        ? undefined
        : {
            x: { ticks: { color: PALETTE.tick }, grid: { color: PALETTE.grid } },
            y: {
              beginAtZero: true,
              ticks: { color: PALETTE.tick, precision: 0 },
              grid: { color: PALETTE.grid },
            },
          },
      ...extra,
    };
  }

  function renderKpis(summary = {}) {
    const el = document.getElementById("analyticsKpis");
    if (!el) return;
    const total = summary.total_bugs_analyzed ?? 0;
    const dupPct = Math.round((summary.duplicate_rate ?? 0) * 100);
    const medianHrs = summary.median_resolution_hours ?? 0;

    el.innerHTML = `
      <div class="card kpi-card"><span class="muted">Total Bugs</span><strong>${escapeHtml(total)}</strong></div>
      <div class="card kpi-card"><span class="muted">Duplicate Rate</span><strong>${escapeHtml(dupPct)}%</strong></div>
      <div class="card kpi-card"><span class="muted">Median Resolution</span><strong>${escapeHtml(medianHrs)}h</strong></div>
    `;
  }

  function renderSeverityChart(dist = {}) {
    const container = document.getElementById("severityChartContainer");
    if (!container) return;

    const sev = dist.by_severity || {};
    const pri = dist.by_priority || {};
    const labels = ["Critical", "High", "Medium", "Low"];
    const values = labels.map((k) => sev[k] ?? 0);

    if (typeof window.Chart !== "function") {
      container.innerHTML = `<p class="muted">Chart.js not loaded.</p>`;
      return;
    }

    const canvas = mountCanvas(container, "drushtiSeverityChart", 200);
    destroyChart("severity");
    charts.severity = new window.Chart(canvas, {
      type: "doughnut",
      data: {
        labels,
        datasets: [
          {
            data: values,
            backgroundColor: [PALETTE.critical, PALETTE.high, PALETTE.medium, PALETTE.low],
            borderWidth: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "right", labels: { color: PALETTE.tick } } },
      },
    });

    const priLine = Object.entries(pri)
      .map(([k, v]) => `${escapeHtml(k)}: <strong>${escapeHtml(v)}</strong>`)
      .join(" · ");
    if (priLine) {
      container.insertAdjacentHTML(
        "beforeend",
        `<div class="muted" style="margin-top:8px;font-size:12px;">Priority: ${priLine}</div>`
      );
    }
  }

  function renderComponentChart(dist = {}) {
    const container = document.getElementById("componentChartContainer");
    if (!container) return;

    const rows = Array.isArray(dist.by_component) ? dist.by_component : [];
    if (typeof window.Chart !== "function") {
      container.innerHTML = `<p class="muted">Chart.js not loaded.</p>`;
      return;
    }

    const canvas = mountCanvas(container, "drushtiComponentChart", 220);
    destroyChart("components");
    charts.components = new window.Chart(canvas, {
      type: "bar",
      data: {
        labels: rows.map((r) => r.component),
        datasets: [
          {
            label: "Total Bugs",
            data: rows.map((r) => r.count ?? 0),
            backgroundColor: PALETTE.blue,
          },
          {
            label: "Critical / High",
            data: rows.map((r) => r.critical_high_count ?? 0),
            backgroundColor: PALETTE.critical,
          },
        ],
      },
      options: baseOptions({
        indexAxis: "y",
        scales: {
          x: {
            beginAtZero: true,
            ticks: { color: PALETTE.tick, precision: 0 },
            grid: { color: PALETTE.grid },
          },
          y: { ticks: { color: PALETTE.tick }, grid: { display: false } },
        },
      }),
    });
  }

  function renderExceptionsAndRootCauses(dist = {}) {
    const container = document.getElementById("exceptionRootCauseContainer");
    if (!container) return;

    const excs = Array.isArray(dist.by_exception_type) ? dist.by_exception_type : [];
    const rcs = Array.isArray(dist.by_root_cause) ? dist.by_root_cause : [];

    container.innerHTML = `
      <div id="drushtiExcSlot"></div>
      <div class="mini-list" style="margin-top:10px;">
        ${
          rcs.length
            ? rcs
                .map(
                  (r) =>
                    `<p style="margin:4px 0;font-size:13px;"><strong>${escapeHtml(r.category)} (${escapeHtml(r.count)}):</strong> ${escapeHtml(r.common_remediation_summary || "")}</p>`
                )
                .join("")
            : `<p class="muted">No root cause buckets for current filter.</p>`
        }
      </div>
    `;

    const slot = document.getElementById("drushtiExcSlot");
    if (!slot || typeof window.Chart !== "function") return;

    const canvas = mountCanvas(slot, "drushtiExceptionChart", 165);
    destroyChart("exceptions");
    charts.exceptions = new window.Chart(canvas, {
      type: "bar",
      data: {
        labels: excs.map((e) => e.exception_type),
        datasets: [
          {
            label: "Occurrences",
            data: excs.map((e) => e.count ?? 0),
            backgroundColor: PALETTE.purple,
          },
        ],
      },
      options: baseOptions(),
    });
  }

  function renderClustersAndTrend(payload = {}) {
    const container = document.getElementById("clustersAndTrendContainer");
    if (!container) return;

    const series = Array.isArray(payload.time_series) ? payload.time_series : [];
    const clusters = Array.isArray(payload.semantic_clusters) ? payload.semantic_clusters : [];

    container.innerHTML = `
      <div id="drushtiTrendSlot"></div>
      <div class="pill-row" style="margin-top:10px;display:flex;flex-wrap:wrap;gap:6px;">
        ${clusters
          .map(
            (c) =>
              `<span class="badge badge-agent">${escapeHtml(c.label)} (${escapeHtml(c.size)})</span>`
          )
          .join("")}
      </div>
    `;

    const slot = document.getElementById("drushtiTrendSlot");
    if (!slot || typeof window.Chart !== "function") return;

    const canvas = mountCanvas(slot, "drushtiTrendChart", 165);
    destroyChart("trend");
    charts.trend = new window.Chart(canvas, {
      type: "line",
      data: {
        labels: series.map((p) => p.bucket),
        datasets: [
          {
            label: "Total Bugs",
            data: series.map((p) => p.total_bugs ?? 0),
            borderColor: PALETTE.cyan,
            backgroundColor: PALETTE.cyan,
            tension: 0.3,
          },
          {
            label: "Critical Bugs",
            data: series.map((p) => p.critical_bugs ?? 0),
            borderColor: PALETTE.critical,
            backgroundColor: PALETTE.critical,
            tension: 0.3,
          },
        ],
      },
      options: baseOptions(),
    });
  }

  function defaultPayload() {
    return {
      summary_metrics: {
        total_bugs_analyzed: 6,
        duplicate_rate: 0.33,
        median_resolution_hours: 27.25,
      },
      distributions: {
        by_severity: { Critical: 2, High: 2, Medium: 1, Low: 1 },
        by_priority: { P1: 2, P2: 2, P3: 1, P4: 1 },
        by_component: [
          { component: "auth-service", count: 3, critical_high_count: 2 },
          { component: "vector-search", count: 1, critical_high_count: 0 },
          { component: "storage-upload", count: 1, critical_high_count: 1 },
          { component: "api-gateway", count: 1, critical_high_count: 1 },
        ],
        by_exception_type: [
          { exception_type: "NullPointerException", count: 2 },
          { exception_type: "TimeoutError", count: 1 },
          { exception_type: "PayloadTooLargeError", count: 1 },
          { exception_type: "GatewayTimeoutException", count: 1 },
        ],
        by_root_cause: [
          {
            category: "null_handling",
            count: 2,
            common_remediation_summary: "Add null/blank guards before dereferencing.",
          },
          {
            category: "configuration",
            count: 1,
            common_remediation_summary: "Validate timeout and index refresh settings.",
          },
        ],
      },
      semantic_clusters: [
        {
          cluster_id: "cl_01",
          label: "Token / session refresh null & expiry errors",
          size: 3,
        },
      ],
      time_series: [
        { bucket: "2026-W44", total_bugs: 2, critical_bugs: 1 },
        { bucket: "2026-W46", total_bugs: 1, critical_bugs: 0 },
        { bucket: "2026-W47", total_bugs: 1, critical_bugs: 0 },
        { bucket: "2026-W48", total_bugs: 2, critical_bugs: 1 },
      ],
    };
  }

  window.DrushtiAnalyticsCharts = {
    render(payload) {
      const data = payload && payload.distributions ? payload : defaultPayload();
      renderKpis(data.summary_metrics);
      renderSeverityChart(data.distributions);
      renderComponentChart(data.distributions);
      renderExceptionsAndRootCauses(data.distributions);
      renderClustersAndTrend(data);
    },
  };
})();