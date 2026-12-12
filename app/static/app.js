const state = {
  token: localStorage.getItem("sc_token"),
  isRegister: false,
  calendarMode: "month",
  conversationId: null,
  plans: [],
  charts: {},
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatPace(secPerKm) {
  if (secPerKm === null || secPerKm === undefined || secPerKm <= 0) return "N/A";
  const totalSecs = Math.round(secPerKm);
  const mins = Math.floor(totalSecs / 60);
  const secs = totalSecs % 60;
  return `${mins}:${String(secs).padStart(2, "0")} min/km`;
}

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || seconds <= 0) return "N/A";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.round(seconds % 60);
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  return `${m}m ${String(s).padStart(2, "0")}s`;
}

function renderChart(canvasId, config) {
  if (state.charts[canvasId]) state.charts[canvasId].destroy();
  const ctx = document.getElementById(canvasId);
  if (!ctx) return;
  Chart.defaults.color = "#94a3b8";
  Chart.defaults.borderColor = "#243047";
  state.charts[canvasId] = new Chart(ctx, {
    ...config,
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#f1f5f9" } } },
      ...(config.options || {}),
    },
  });
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
  if (options.body && !(options.body instanceof FormData) && typeof options.body !== "string") {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const resp = await fetch(path, { ...options, headers });
  if (resp.status === 401) {
    logout();
    throw new Error("Session expired. Please sign in again.");
  }
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(err.detail || "Request failed");
  }
  if (resp.status === 204) return null;
  return resp.json();
}

function showBanner(msg) {
  const b = document.getElementById("banner");
  b.textContent = msg;
  b.classList.remove("hidden");
  setTimeout(() => b.classList.add("hidden"), 4000);
}

function logout() {
  localStorage.removeItem("sc_token");
  state.token = null;
  document.getElementById("app-view").classList.add("hidden");
  document.getElementById("auth-view").classList.remove("hidden");
}

async function initApp() {
  if (!state.token) {
    document.getElementById("auth-view").classList.remove("hidden");
    return;
  }
  try {
    const me = await api("/api/v1/auth/me");
    document.getElementById("user-email").textContent = me.email;
    document.getElementById("auth-view").classList.add("hidden");
    document.getElementById("app-view").classList.remove("hidden");
    await loadDashboard();
  } catch {
    logout();
  }
}

async function loadDashboard() {
  const currentYear = new Date().getFullYear();
  const [perf, yoy, acts, plans, races] = await Promise.all([
    api("/api/v1/performance/summary?days=90"),
    api(`/api/v1/performance/yoy?year=${currentYear}&compare_year=${currentYear - 1}&ytd=true`),
    api("/api/v1/strava/activities?limit=5"),
    api("/api/v1/training-plans"),
    api("/api/v1/races"),
  ]);
  state.plans = plans;
  const nextRace = races[0];
  const deltaHtml = yoy.distance_delta_pct !== null
    ? `<div class="kpi-delta ${yoy.distance_delta_pct >= 0 ? "pos" : "neg"}">${yoy.distance_delta_pct >= 0 ? "+" : ""}${yoy.distance_delta_pct}% vs ${currentYear - 1}</div>`
    : `<div class="kpi-delta muted">No prior year data</div>`;

  document.getElementById("dashboard-cards").innerHTML = `
    <div class="card"><div class="muted small">YTD Distance (${currentYear})</div><div class="kpi-value">${yoy.primary.total_distance_km} km</div>${deltaHtml}</div>
    <div class="card"><div class="muted small">Avg Weekly Volume</div><div class="kpi-value">${perf.average_weekly_km} km</div><div class="kpi-delta muted">${perf.sessions_per_week} runs/wk</div></div>
    <div class="card"><div class="muted small">Consistency (90d)</div><div class="kpi-value">${perf.consistency_score}%</div><div class="kpi-delta muted">${perf.total_runs} valid runs</div></div>
    <div class="card"><div class="muted small">Next Race</div><div class="kpi-value">${nextRace ? `${nextRace.days_until_race}d` : "—"}</div><div class="kpi-delta muted">${nextRace ? escapeHtml(nextRace.name) : "No race set"}</div></div>
  `;

  renderChart("chart-dash-weekly", {
    type: "bar",
    data: {
      labels: perf.weekly_volume.map((w) => w.week_start),
      datasets: [{ label: "Weekly km", data: perf.weekly_volume.map((w) => w.distance_km), backgroundColor: "#fc4c02", borderRadius: 4 }],
    },
  });

  const yoyDatasets = [
    { label: `${yoy.primary.year}`, data: yoy.primary.cumulative_km, borderColor: "#fc4c02", backgroundColor: "rgba(252,76,2,0.12)", tension: 0.3, fill: true },
  ];
  if (yoy.comparison) {
    yoyDatasets.push({ label: `${yoy.comparison.year}`, data: yoy.comparison.cumulative_km, borderColor: "#38bdf8", borderDash: [5, 5], tension: 0.3 });
  }
  renderChart("chart-dash-yoy", { type: "line", data: { labels: MONTHS, datasets: yoyDatasets } });

  const activePlan = plans.find((p) => p.status === "active");
  const upcoming = activePlan
    ? activePlan.weeks.flatMap((w) => w.workouts).filter((w) => w.status === "planned").slice(0, 5)
    : [];
  document.getElementById("upcoming-workouts").innerHTML = upcoming.length
    ? upcoming.map((w) => `<div class="list-item"><strong>${w.scheduled_date}</strong> — ${escapeHtml(w.title)} <span class="badge ${w.intensity}">${w.intensity}</span></div>`).join("")
    : `<p class="muted">No upcoming workouts. Generate a plan from Races.</p>`;
  document.getElementById("recent-activities").innerHTML = acts.length
    ? acts.map((a) => `<div class="list-item"><strong>${escapeHtml(a.name)}</strong> — ${(a.distance_meters / 1000).toFixed(1)} km · ${escapeHtml(a.activity_type)}</div>`).join("")
    : `<p class="muted">No Strava activities synced yet.</p>`;
}

async function loadPerformance() {
  const days = document.getElementById("perf-window").value;
  const yearSel = document.getElementById("yoy-year");
  const cmpSel = document.getElementById("yoy-compare-year");
  const ytd = document.getElementById("yoy-ytd").checked;
  const currentYear = new Date().getFullYear();
  const year = yearSel.value || currentYear;
  const cmpYear = cmpSel.value || (currentYear - 1);

  const [p, yoy] = await Promise.all([
    api(`/api/v1/performance/summary?days=${days}`),
    api(`/api/v1/performance/yoy?year=${year}&compare_year=${cmpYear}&ytd=${ytd}`),
  ]);

  if (!yearSel.options.length) {
    const years = yoy.available_years.length ? yoy.available_years : [currentYear, currentYear - 1];
    yearSel.innerHTML = years.map((y) => `<option value="${y}" ${y == year ? "selected" : ""}>${y}</option>`).join("");
    cmpSel.innerHTML = years.map((y) => `<option value="${y}" ${y == cmpYear ? "selected" : ""}>${y}</option>`).join("");
  }
  document.getElementById("yoy-cutoff-label").textContent = `Comparison window: ${yoy.cutoff_label}`;

  document.getElementById("yoy-kpis").innerHTML = `
    <div class="card"><div class="muted small">Total Distance (${yoy.primary.year})</div><div class="kpi-value">${yoy.primary.total_distance_km} km</div><div class="kpi-delta muted">vs ${yoy.comparison?.total_distance_km ?? 0} km</div></div>
    <div class="card"><div class="muted small">Runs (${yoy.primary.year})</div><div class="kpi-value">${yoy.primary.total_runs}</div><div class="kpi-delta muted">vs ${yoy.comparison?.total_runs ?? 0}</div></div>
    <div class="card"><div class="muted small">Longest Run</div><div class="kpi-value">${yoy.primary.longest_run_km} km</div><div class="kpi-delta muted">Avg pace: ${formatPace(yoy.primary.avg_pace_sec_per_km)}</div></div>
    <div class="card"><div class="muted small">Elevation Gain</div><div class="kpi-value">${yoy.primary.elevation_gain_m} m</div><div class="kpi-delta muted">${yoy.primary.active_weeks} / ${yoy.primary.total_weeks_in_period} active weeks</div></div>
  `;

  renderChart("chart-yoy-monthly", {
    type: "bar",
    data: {
      labels: MONTHS,
      datasets: [
        { label: `${yoy.primary.year}`, data: yoy.primary.monthly_km, backgroundColor: "#fc4c02", borderRadius: 4 },
        ...(yoy.comparison ? [{ label: `${yoy.comparison.year}`, data: yoy.comparison.monthly_km, backgroundColor: "#38bdf8", borderRadius: 4 }] : []),
      ],
    },
  });

  renderChart("chart-yoy-cumulative", {
    type: "line",
    data: {
      labels: MONTHS,
      datasets: [
        { label: `${yoy.primary.year}`, data: yoy.primary.cumulative_km, borderColor: "#fc4c02", tension: 0.3 },
        ...(yoy.comparison ? [{ label: `${yoy.comparison.year}`, data: yoy.comparison.cumulative_km, borderColor: "#38bdf8", borderDash: [5, 5], tension: 0.3 }] : []),
      ],
    },
  });

  renderChart("chart-yoy-pace", {
    type: "line",
    data: {
      labels: MONTHS,
      datasets: [
        { label: `${yoy.primary.year} (min/km)`, data: yoy.primary.monthly_pace_sec_per_km.map((v) => v ? +(v / 60).toFixed(2) : null), borderColor: "#2dd4bf", spanGaps: true, tension: 0.3 },
        ...(yoy.comparison ? [{ label: `${yoy.comparison.year} (min/km)`, data: yoy.comparison.monthly_pace_sec_per_km.map((v) => v ? +(v / 60).toFixed(2) : null), borderColor: "#a855f7", borderDash: [4, 4], spanGaps: true, tension: 0.3 }] : []),
      ],
    },
  });

  renderChart("chart-intensity", {
    type: "doughnut",
    data: {
      labels: ["Easy %", "Moderate %", "Hard %"],
      datasets: [{ data: [p.intensity_distribution.easy_pct, p.intensity_distribution.moderate_pct, p.intensity_distribution.hard_pct], backgroundColor: ["#22c55e", "#f59e0b", "#ef4444"], borderWidth: 0 }],
    },
  });

  renderChart("chart-long-run", {
    type: "line",
    data: {
      labels: p.weekly_volume.map((w) => w.week_start),
      datasets: [{ label: "Long Run (km)", data: p.long_run_progression_km, borderColor: "#38bdf8", backgroundColor: "rgba(56,189,248,0.12)", fill: true, tension: 0.3 }],
    },
  });

  document.getElementById("performance-predictions").innerHTML = `
    <div class="list">
      <div class="list-item"><strong>Threshold Pace:</strong> ${formatPace(p.threshold_pace.value)} <span class="muted small">(${p.threshold_pace.confidence})</span></div>
      ${p.race_predictions.map((r) => `<div class="list-item"><strong>${r.race_type.toUpperCase()}</strong>: ${r.predicted_time_seconds ? `${formatDuration(r.predicted_time_seconds)} (${formatPace(r.predicted_pace_sec_per_km)})` : "Insufficient data"} <span class="muted small">[${r.confidence}]</span></div>`).join("")}
    </div>
  `;
}

async function loadCalendar() {
  const plans = await api("/api/v1/training-plans");
  state.plans = plans;
  const sel = document.getElementById("calendar-plan-select");
  sel.innerHTML = plans.map((p) => `<option value="${p.id}">Plan #${p.id} (v${p.version} · ${p.status})</option>`).join("");
  const container = document.getElementById("calendar-container");
  if (!plans.length) {
    container.innerHTML = `<div class="card"><p class="muted">No training plans yet. Create a race and generate a plan.</p></div>`;
    return;
  }
  const plan = plans.find((p) => String(p.id) === sel.value) || plans[0];
  const weeks = state.calendarMode === "week" ? plan.weeks.slice(0, 1) : plan.weeks;
  container.innerHTML = weeks.map((w) => `
    <div class="card mt">
      <div class="section-header">
        <h4>Week ${w.week_number} — ${escapeHtml(w.phase.replace("_", " ").toUpperCase())}</h4>
        <span class="muted small">${w.target_distance_km} km · ${w.target_sessions} runs</span>
      </div>
      <div class="list mt">
        ${w.workouts.map((wk) => `
          <div class="list-item row" style="justify-content:space-between">
            <div>
              <strong>${wk.scheduled_date}</strong> · ${escapeHtml(wk.title)} (${wk.target_distance_km ?? 0} km)
              <span class="badge ${wk.intensity}">${wk.intensity}</span>
              <span class="muted small">[${wk.status}]</span>
            </div>
            ${wk.workout_type !== "rest" && wk.status !== "completed" ? `<button class="btn secondary small" onclick="markWorkoutDone(${wk.id})">Mark Done</button>` : ""}
          </div>
        `).join("")}
      </div>
    </div>
  `).join("");
}

window.markWorkoutDone = async (id) => {
  await api(`/api/v1/training-plans/workouts/${id}`, { method: "PATCH", body: { status: "completed" } });
  showBanner("Workout marked completed.");
  await loadCalendar();
};

async function loadRaces() {
  const races = await api("/api/v1/races");
  document.getElementById("races-list").innerHTML = races.length
    ? races.map((r) => `
      <div class="list-item">
        <strong>${escapeHtml(r.name)}</strong> (${r.race_type} · ${r.race_date} · Priority ${r.priority})<br/>
        <span class="muted small">${escapeHtml(r.preparation_assessment)}</span>
        <div class="row mt">
          <button class="btn primary small" onclick="generatePlan(${r.id})">Generate Plan</button>
          <button class="btn secondary small" onclick="deleteRace(${r.id})">Delete</button>
        </div>
      </div>
    `).join("")
    : `<p class="muted">No target races yet.</p>`;
}

window.generatePlan = async (raceId) => {
  await api("/api/v1/training-plans/generate", { method: "POST", body: { race_id: raceId } });
  showBanner("Training plan generated!");
  await loadCalendar();
};

window.deleteRace = async (raceId) => {
  await api(`/api/v1/races/${raceId}`, { method: "DELETE" });
  showBanner("Race deleted.");
  await loadRaces();
};

async function loadSettings() {
  const [prof, strava] = await Promise.all([
    api("/api/v1/athlete/profile"),
    api("/api/v1/strava/status"),
  ]);
  document.getElementById("prof-age").value = prof.age ?? "";
  document.getElementById("prof-exp").value = prof.experience_level ?? "";
  document.getElementById("prof-hours").value = prof.weekly_availability_hours ?? "";
  document.getElementById("prof-rest").value = (prof.preferred_rest_days || []).join(", ");
  document.getElementById("prof-limits").value = prof.limitations ?? "";
  document.getElementById("strava-status-box").innerHTML = strava.connected
    ? `<p>Connected (Athlete #${strava.strava_athlete_id}) — Status: <strong>${escapeHtml(strava.sync_status)}</strong></p>`
    : `<p class="muted">Not connected to Strava.</p>`;
}

document.getElementById("tab-login").onclick = () => {
  state.isRegister = false;
  document.getElementById("tab-login").classList.add("active");
  document.getElementById("tab-register").classList.remove("active");
  document.getElementById("name-field").classList.add("hidden");
  document.getElementById("auth-submit").textContent = "Sign In";
};

document.getElementById("tab-register").onclick = () => {
  state.isRegister = true;
  document.getElementById("tab-register").classList.add("active");
  document.getElementById("tab-login").classList.remove("active");
  document.getElementById("name-field").classList.remove("hidden");
  document.getElementById("auth-submit").textContent = "Create Account";
};

document.getElementById("auth-form").onsubmit = async (e) => {
  e.preventDefault();
  const email = document.getElementById("auth-email").value;
  const password = document.getElementById("auth-password").value;
  const fullName = document.getElementById("auth-name").value;
  const errEl = document.getElementById("auth-error");
  errEl.textContent = "";
  try {
    if (state.isRegister) {
      await api("/api/v1/auth/register", { method: "POST", body: { email, password, full_name: fullName || null } });
    }
    const form = new URLSearchParams({ username: email, password });
    const tok = await fetch("/api/v1/auth/login", { method: "POST", body: form }).then((r) => {
      if (!r.ok) throw new Error("Invalid credentials");
      return r.json();
    });
    state.token = tok.access_token;
    localStorage.setItem("sc_token", state.token);
    await initApp();
  } catch (err) {
    errEl.textContent = err.message;
  }
};

document.getElementById("logout-btn").onclick = logout;

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.onclick = async () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".section").forEach((s) => s.classList.remove("active"));
    btn.classList.add("active");
    const sec = btn.dataset.section;
    document.getElementById(`section-${sec}`).classList.add("active");
    if (sec === "dashboard") await loadDashboard();
    if (sec === "calendar") await loadCalendar();
    if (sec === "performance") await loadPerformance();
    if (sec === "races") await loadRaces();
    if (sec === "settings") await loadSettings();
  };
});

document.getElementById("cal-view-week").onclick = () => { state.calendarMode = "week"; loadCalendar(); };
document.getElementById("cal-view-month").onclick = () => { state.calendarMode = "month"; loadCalendar(); };
document.getElementById("perf-window").onchange = loadPerformance;
document.getElementById("yoy-year").onchange = loadPerformance;
document.getElementById("yoy-compare-year").onchange = loadPerformance;
document.getElementById("yoy-ytd").onchange = loadPerformance;

document.getElementById("btn-match-workouts").onclick = async () => {
  const planId = document.getElementById("calendar-plan-select").value;
  if (!planId) return;
  await api(`/api/v1/coach/plans/${planId}/match`, { method: "POST" });
  showBanner("Workouts matched against Strava activities.");
  await loadCalendar();
};

document.getElementById("race-form").onsubmit = async (e) => {
  e.preventDefault();
  await api("/api/v1/races", {
    method: "POST",
    body: {
      name: document.getElementById("race-name").value,
      race_type: document.getElementById("race-type").value,
      distance_meters: Number(document.getElementById("race-distance").value),
      race_date: document.getElementById("race-date").value,
      priority: document.getElementById("race-priority").value,
    },
  });
  showBanner("Race created.");
  e.target.reset();
  await loadRaces();
};

document.getElementById("coach-form").onsubmit = async (e) => {
  e.preventDefault();
  const input = document.getElementById("coach-input");
  const msg = input.value;
  input.value = "";
  const box = document.getElementById("coach-messages");
  box.innerHTML += `<div class="msg user">${escapeHtml(msg)}</div>`;
  const resp = await api("/api/v1/coach/chat", {
    method: "POST",
    body: { message: msg, conversation_id: state.conversationId },
  });
  box.innerHTML += `<div class="msg assistant">${escapeHtml(resp.content)}</div>`;
  box.scrollTop = box.scrollHeight;
};

document.getElementById("btn-evaluate-adapt").onclick = async () => {
  const plan = state.plans[0];
  if (!plan) return showBanner("No active plan to evaluate.");
  const adapt = await api(`/api/v1/coach/plans/${plan.id}/adapt`, { method: "POST" });
  document.getElementById("adaptation-box").innerHTML = `
    <div class="list-item">
      <strong>${escapeHtml(adapt.recommendation_type)}</strong>: ${escapeHtml(adapt.reason)}
      <div class="row mt">
        <button class="btn primary small" onclick="decideAdapt(${adapt.id}, 'accept')">Accept</button>
        <button class="btn secondary small" onclick="decideAdapt(${adapt.id}, 'reject')">Reject</button>
      </div>
    </div>
  `;
};

window.decideAdapt = async (id, decision) => {
  await api(`/api/v1/coach/adaptations/${id}/decision`, { method: "POST", body: { decision } });
  showBanner(`Adaptation ${decision}ed.`);
  document.getElementById("adaptation-box").innerHTML = "";
};

document.getElementById("profile-form").onsubmit = async (e) => {
  e.preventDefault();
  const restRaw = document.getElementById("prof-rest").value;
  await api("/api/v1/athlete/profile", {
    method: "PUT",
    body: {
      age: document.getElementById("prof-age").value ? Number(document.getElementById("prof-age").value) : null,
      experience_level: document.getElementById("prof-exp").value || null,
      weekly_availability_hours: document.getElementById("prof-hours").value ? Number(document.getElementById("prof-hours").value) : null,
      preferred_rest_days: restRaw ? restRaw.split(",").map((s) => s.trim()).filter(Boolean) : [],
      limitations: document.getElementById("prof-limits").value || null,
    },
  });
  showBanner("Profile saved.");
};

document.getElementById("btn-strava-connect").onclick = async () => {
  const res = await api("/api/v1/strava/connect");
  window.open(res.authorize_url, "_blank");
};

document.getElementById("btn-strava-sync").onclick = async () => {
  const res = await api("/api/v1/strava/sync", { method: "POST" });
  showBanner(`Synced: ${res.imported_count} imported, ${res.updated_count} updated.`);
  await loadSettings();
};

document.getElementById("csv-import-form").onsubmit = async (e) => {
  e.preventDefault();
  const fileInput = document.getElementById("csv-file-input");
  if (!fileInput.files.length) return;
  const form = new FormData();
  form.append("file", fileInput.files[0]);
  const overwrite = document.getElementById("csv-overwrite").checked;
  const res = await api(`/api/v1/activities/import?overwrite=${overwrite}`, { method: "POST", body: form });
  const errSummary = res.errors && res.errors.length ? ` | Errors: ${res.errors.slice(0, 3).join("; ")}` : "";
  document.getElementById("csv-import-result").textContent =
    `Imported: ${res.imported_count}, Skipped: ${res.skipped_count}, Failed: ${res.failed_count}${errSummary}`;
  showBanner("CSV import completed.");
  fileInput.value = "";
};

initApp();
