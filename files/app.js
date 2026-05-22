// ─── NETWATCH frontend ──────────────────────────────────────────────
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

let currentHours = 24;
let speedChart = null;

// ─── Hjälpare ───────────────────────────────────────────────────────
const fmt = (n, d = 1) => (n === null || n === undefined ? "—" : n.toFixed(d));
const fmtInt = (n) => (n === null || n === undefined ? "—" : Math.round(n));
const days = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("sv-SE", { hour12: false });
}

function fmtRelative(iso) {
  if (!iso) return "no data";
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return `${Math.round(diff)}s ago`;
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)}h ago`;
  return `${Math.round(diff / 86400)}d ago`;
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return res.json();
}

// ─── Klocka ─────────────────────────────────────────────────────────
function tickClock() {
  const now = new Date();
  const h = String(now.getHours()).padStart(2, "0");
  const m = String(now.getMinutes()).padStart(2, "0");
  const s = String(now.getSeconds()).padStart(2, "0");
  $("#clock").textContent = `${h}:${m}:${s}`;
}
setInterval(tickClock, 1000);
tickClock();

// ─── Status ─────────────────────────────────────────────────────────
async function refreshStatus() {
  try {
    const s = await api("/api/control/status");
    const dot = $("#status-dot");
    const txt = $("#status-text");
    const toggle = $("#toggle-label");

    if (s.currently_testing) {
      dot.className = "status-dot testing";
      txt.textContent = "testing...";
      $("#test-progress").classList.add("active");
      $("#btn-test").disabled = true;
    } else {
      $("#test-progress").classList.remove("active");
      $("#btn-test").disabled = false;
      if (s.running) {
        dot.className = "status-dot live";
        txt.textContent = `auto · ${s.interval}s`;
      } else {
        dot.className = "status-dot";
        txt.textContent = "idle";
      }
    }
    toggle.textContent = s.running ? "STOP AUTO" : "START AUTO";

    let plat = `os: ${s.platform.toLowerCase()}`;
    if (s.has_gpio) plat += " · gpio:on";
    $("#platform-info").textContent = plat;

    if (s.last_run) {
      $("#last-run-info").textContent = `last run: ${fmtRelative(s.last_run)}`;
    }
  } catch (e) {
    console.error("status fel:", e);
  }
}

// ─── Stats ─────────────────────────────────────────────────────────
async function refreshStats() {
  const s = await api("/api/stats");
  $("#stat-total").textContent = s.total_measurements;
  $("#stat-errors").textContent = `${s.error_count} errors (${fmt(s.error_rate, 0)}%)`;
  $("#stat-avg-down").innerHTML = `${fmt(s.avg_download)}<span class="unit">Mbps</span>`;
  $("#stat-min-down").innerHTML = `${fmt(s.min_download)}<span class="unit">Mbps</span>`;

  if (s.latest && s.latest.download_mbps !== null) {
    $("#stat-latest-down").innerHTML = `${fmt(s.latest.download_mbps)}<span class="unit">Mbps</span>`;
    $("#stat-latest-up").innerHTML = `${fmt(s.latest.upload_mbps)}<span class="unit">Mbps</span>`;
    $("#stat-latest-ping").textContent = `ping ${fmt(s.latest.ping_ms, 0)}ms`;
    $("#stat-latest-time").textContent = fmtRelative(s.latest.timestamp);
  }
}

// ─── Chart ─────────────────────────────────────────────────────────
async function refreshChart() {
  const query = currentHours > 0 ? `?hours=${currentHours}` : "";
  const data = await api(`/api/measurements${query}`);
  const ok = data
    .filter((d) => d.download_mbps !== null)
    .reverse(); // äldst först

  const ctx = $("#chart-speed").getContext("2d");
  const phosphor = getComputedStyle(document.documentElement)
    .getPropertyValue("--phosphor").trim();
  const amber = getComputedStyle(document.documentElement)
    .getPropertyValue("--amber").trim();
  const dim = getComputedStyle(document.documentElement)
    .getPropertyValue("--text-faint").trim();

  const config = {
    type: "line",
    data: {
      datasets: [
        {
          label: "DOWNLOAD",
          data: ok.map((d) => ({ x: d.timestamp, y: d.download_mbps })),
          borderColor: phosphor,
          backgroundColor: "rgba(0, 255, 127, 0.08)",
          borderWidth: 1.5,
          pointRadius: 0,
          pointHoverRadius: 4,
          tension: 0.3,
          fill: true,
        },
        {
          label: "UPLOAD",
          data: ok.map((d) => ({ x: d.timestamp, y: d.upload_mbps })),
          borderColor: amber,
          backgroundColor: "transparent",
          borderWidth: 1.5,
          pointRadius: 0,
          pointHoverRadius: 4,
          tension: 0.3,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          position: "top",
          align: "end",
          labels: {
            color: "#c8e6c8",
            font: { family: "JetBrains Mono", size: 10 },
            usePointStyle: true,
            pointStyle: "rect",
            padding: 14,
          },
        },
        tooltip: {
          backgroundColor: "#0a0e0a",
          borderColor: phosphor,
          borderWidth: 1,
          titleColor: phosphor,
          bodyColor: "#c8e6c8",
          titleFont: { family: "JetBrains Mono", size: 10 },
          bodyFont: { family: "JetBrains Mono", size: 11 },
          padding: 10,
          displayColors: false,
        },
      },
      scales: {
        x: {
          type: "time",
          time: { tooltipFormat: "yyyy-MM-dd HH:mm" },
          ticks: { color: dim, font: { family: "JetBrains Mono", size: 9 } },
          grid: { color: "rgba(31, 42, 31, 0.5)" },
        },
        y: {
          beginAtZero: true,
          ticks: { color: dim, font: { family: "JetBrains Mono", size: 9 } },
          grid: { color: "rgba(31, 42, 31, 0.5)" },
          title: {
            display: true,
            text: "Mbps",
            color: dim,
            font: { family: "JetBrains Mono", size: 10 },
          },
        },
      },
    },
  };

  if (speedChart) {
    speedChart.data = config.data;
    speedChart.update();
  } else {
    speedChart = new Chart(ctx, config);
  }
}

// ─── Heatmap ───────────────────────────────────────────────────────
async function refreshHeatmap() {
  const data = await api("/api/heatmap");
  const container = $("#heatmap");
  container.innerHTML = "";

  // Hörnruta (tom)
  container.appendChild(document.createElement("div"));

  // Timme-rubrikrad
  for (let h = 0; h < 24; h++) {
    const cell = document.createElement("div");
    cell.className = "heatmap-hour-label";
    cell.textContent = h % 3 === 0 ? String(h).padStart(2, "0") : "";
    container.appendChild(cell);
  }

  // Hitta min/max för färgskala
  const values = data.map((d) => d.avg);
  const min = values.length ? Math.min(...values) : 0;
  const max = values.length ? Math.max(...values) : 100;
  const lookup = {};
  data.forEach((d) => {
    lookup[`${d.dow}-${d.hour}`] = d;
  });

  // 7 rader × 24 timmar
  for (let dow = 0; dow < 7; dow++) {
    const label = document.createElement("div");
    label.className = "heatmap-label";
    label.textContent = days[dow];
    container.appendChild(label);

    for (let h = 0; h < 24; h++) {
      const cell = document.createElement("div");
      cell.className = "heatmap-cell";
      const entry = lookup[`${dow}-${h}`];
      if (entry) {
        const t = max === min ? 0.5 : (entry.avg - min) / (max - min);
        cell.style.background = colorScale(t);
        cell.style.color = t > 0.4 ? "#000" : "rgba(255,255,255,0.8)";
        cell.textContent = Math.round(entry.avg);
        cell.title = `${days[dow]} ${String(h).padStart(2, "0")}:00\n${entry.avg.toFixed(1)} Mbps (n=${entry.count})`;
      } else {
        cell.classList.add("empty");
      }
      container.appendChild(cell);
    }
  }
}

function colorScale(t) {
  // 0 = röd → gul → grön = 1
  if (t < 0.5) {
    const k = t * 2;
    const r = 255;
    const g = Math.round(77 + (184 - 77) * k);
    const b = Math.round(77 + (77 - 77) * k);
    return `rgb(${r},${g},${b})`;
  } else {
    const k = (t - 0.5) * 2;
    const r = Math.round(255 + (0 - 255) * k);
    const g = Math.round(184 + (255 - 184) * k);
    const b = Math.round(77 + (127 - 77) * k);
    return `rgb(${r},${g},${b})`;
  }
}

// ─── Tabeller ──────────────────────────────────────────────────────
async function refreshTables() {
  const all = await api("/api/measurements?limit=200");
  const ok = all.filter((d) => d.download_mbps !== null);

  // Worst offenders
  const worst = [...ok].sort((a, b) => a.download_mbps - b.download_mbps).slice(0, 10);
  const wtb = $("#worst-table tbody");
  if (worst.length === 0) {
    wtb.innerHTML = `<tr><td colspan="5" class="empty">— no data —</td></tr>`;
  } else {
    wtb.innerHTML = worst
      .map(
        (r, i) => `
      <tr>
        <td>${fmtTime(r.timestamp)}</td>
        <td class="num ${i < 3 ? "worst" : "bad"}">${fmt(r.download_mbps)}</td>
        <td class="num">${fmt(r.upload_mbps)}</td>
        <td class="num">${fmt(r.ping_ms, 0)} ms</td>
        <td class="num">${fmtInt(r.signal_dbm)}</td>
      </tr>`
      )
      .join("");
  }

  // Log – senaste 20
  const logTb = $("#log-table tbody");
  if (all.length === 0) {
    logTb.innerHTML = `<tr><td colspan="7" class="empty">— no data —</td></tr>`;
  } else {
    logTb.innerHTML = all
      .slice(0, 20)
      .map(
        (r) => `
      <tr>
        <td>${fmtTime(r.timestamp)}</td>
        <td>${r.ssid || "—"}</td>
        <td class="num">${r.error ? '<span class="worst">FAIL</span>' : fmt(r.download_mbps)}</td>
        <td class="num">${fmt(r.upload_mbps)}</td>
        <td class="num">${fmt(r.ping_ms, 0)}</td>
        <td class="num">${fmtInt(r.signal_dbm)} dBm</td>
        <td class="dim" style="font-size:10px">${r.server_name || r.error || "—"}</td>
      </tr>`
      )
      .join("");
  }
}

// ─── Refresh-orkestrering ──────────────────────────────────────────
async function refreshAll() {
  await Promise.all([refreshStatus(), refreshStats(), refreshChart(), refreshHeatmap(), refreshTables()]);
}

// ─── Event handlers ─────────────────────────────────────────────────
$("#btn-test").addEventListener("click", async () => {
  $("#btn-test").disabled = true;
  $("#test-progress").classList.add("active");
  try {
    await api("/api/test", { method: "POST" });
  } catch (e) {
    console.error(e);
  }
  await refreshAll();
});

$("#btn-toggle").addEventListener("click", async () => {
  const s = await api("/api/control/status");
  if (s.running) {
    await api("/api/control/stop", { method: "POST" });
  } else {
    const interval = parseInt($("#interval-select").value, 10);
    await api("/api/control/start", {
      method: "POST",
      body: JSON.stringify({ interval }),
    });
  }
  refreshStatus();
});

$("#interval-select").addEventListener("change", async () => {
  const s = await api("/api/control/status");
  if (s.running) {
    const interval = parseInt($("#interval-select").value, 10);
    await api("/api/control/stop", { method: "POST" });
    await api("/api/control/start", {
      method: "POST",
      body: JSON.stringify({ interval }),
    });
    refreshStatus();
  }
});

$("#btn-clear").addEventListener("click", async () => {
  if (!confirm("Radera ALL mätdata? Detta kan inte ångras.")) return;
  await api("/api/clear", { method: "POST" });
  await refreshAll();
});

$$(".time-btn").forEach((b) => {
  b.addEventListener("click", () => {
    $$(".time-btn").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    currentHours = parseInt(b.dataset.hours, 10);
    refreshChart();
  });
});

// ─── Init ──────────────────────────────────────────────────────────
refreshAll();
setInterval(refreshStatus, 3000);
setInterval(() => {
  refreshStats();
  refreshChart();
  refreshHeatmap();
  refreshTables();
}, 30000);
