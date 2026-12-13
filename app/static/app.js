const state = {
  token: localStorage.getItem("sc_token"),
  isRegister: false,
  calendarMode: "month",
  calendarOffset: 0,
  conversationId: null,
  plans: [],
  racePredictions: [],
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

function formatEffortName(type) {
  return ({
    "1_mile": "1 Mile",
    "3k": "3K",
    "5k": "5K",
    "10k": "10K",
    "15k": "15K",
    half_marathon: "Half Marathon",
    "30k": "30K",
    marathon: "Marathon",
  })[type] || String(type || "").replace(/[_-]+/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function raceDistanceMeters(type) {
  return ({ "5k": 5000, "10k": 10000, half_marathon: 21097.5, marathon: 42195 })[type] || 10000;
}

function formatPaceRange(minSeconds, maxSeconds) {
  if (minSeconds == null || maxSeconds == null) return "Pace guided by effort";
  const pace = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2, "0")}/km`;
  return `${pace(minSeconds)}–${pace(maxSeconds)}/km`;
}

function renderChart(canvasId, config) {
  if (state.charts[canvasId]) state.charts[canvasId].destroy();
  const ctx = document.getElementById(canvasId);
  if (!ctx) return;
  Chart.defaults.color = "#88766e";
  Chart.defaults.borderColor = "#ebdfd2";
  state.charts[canvasId] = new Chart(ctx, {
    ...config,
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#5d4940", usePointStyle: true, pointStyle: "circle", padding: 18 } } },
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
  state.racePredictions = p.race_predictions || [];

  const years = [...new Set([
    ...yoy.available_years,
    Number(year),
    Number(cmpYear),
    currentYear,
    currentYear - 1,
  ])].sort((a, b) => b - a);
  yearSel.innerHTML = years.map((y) => `<option value="${y}">${y}</option>`).join("");
  cmpSel.innerHTML = years.map((y) => `<option value="${y}">${y}</option>`).join("");
  yearSel.value = String(year);
  cmpSel.value = String(cmpYear);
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
      ${p.race_predictions.map((r) => {
        const estimated = r.predicted_time_seconds;
        const recorded = r.best_recorded_time_seconds;
        const scaleMax = Math.max(estimated || 0, recorded || 0, 1);
        return `<div class="effort-comparison">
          <div class="effort-heading"><strong>${formatEffortName(r.race_type)}</strong><span class="muted small">${r.confidence} confidence</span></div>
          <div class="effort-columns">
            <div class="effort-result estimated"><span class="muted small">Estimated time to achieve</span><strong>${estimated ? formatDuration(estimated) : "Not enough recent data"}</strong><span>${formatPace(r.predicted_pace_sec_per_km)}</span>${estimated ? `<small>+${r.endurance_adjustment_pct}% endurance adjustment · longest recent run ${r.longest_recent_run_km} km</small>` : ""}<div class="effort-bar"><i style="width:${estimated ? Math.max(8, estimated / scaleMax * 100) : 0}%"></i></div></div>
            <div class="effort-result historical"><span class="muted small">Best comparable result (equivalent)</span><strong>${recorded ? formatDuration(recorded) : "No comparable run"}</strong><span>${formatPace(r.best_recorded_pace_sec_per_km)}</span>${recorded ? `<small>${escapeHtml(r.best_recorded_activity_name || "Recorded activity")} · ${escapeHtml(r.best_recorded_activity_date)} · actual ${r.best_recorded_distance_km} km; distance-equivalent projection</small><div class="effort-bar"><i style="width:${Math.max(8, recorded / scaleMax * 100)}%"></i></div>` : ""}</div>
          </div>
          <small class="muted">The estimate is a goal projection; the comparison is based on your fastest comparable recorded activity. Equivalent times are estimates, not official timed race results. ${escapeHtml(r.basis)}</small>
        </div>`;
      }).join("")}
    </div>
  `;
}

function parseGoalSeconds(value) {
  const text = value.trim();
  if (!text) return null;
  if (/^\d+(?:\.\d+)?$/.test(text)) return Math.round(Number(text) * 60);
  const parts = text.split(":").map(Number);
  if (parts.some((part) => !Number.isFinite(part) || part < 0) || parts.length > 3) return null;
  if (parts.length === 2) return Math.round(parts[0] * 60 + parts[1]);
  if (parts.length === 3) return Math.round(parts[0] * 3600 + parts[1] * 60 + parts[2]);
  return null;
}

function loadRaceCalculator() {
  if (!state.racePredictions.length) {
    api("/api/v1/performance/summary?days=90").then((summary) => {
      state.racePredictions = summary.race_predictions || [];
      loadRaceCalculator();
    }).catch((err) => showBanner(err.message));
    return;
  }
  const labels = { "5k": "5K", "10k": "10K", half_marathon: "Half marathon", marathon: "Marathon" };
  document.getElementById("calculator-predictions").innerHTML = state.racePredictions.filter((r) => labels[r.race_type]).map((r) => `<article class="card"><span class="muted small">${labels[r.race_type]} · current estimate</span><div class="kpi-value">${r.predicted_time_seconds ? formatDuration(r.predicted_time_seconds) : "—"}</div><div class="kpi-delta muted">${r.predicted_pace_sec_per_km ? formatPace(r.predicted_pace_sec_per_km) : "Insufficient activity data"} · ${r.confidence}</div></article>`).join("");
  const result = document.getElementById("calc-result");
  const calculate = () => {
    const distance = document.getElementById("calc-distance").value === "custom" ? Number(document.getElementById("calc-custom-km").value) : Number(document.getElementById("calc-distance").value);
    const seconds = parseGoalSeconds(document.getElementById("calc-goal-time").value);
    if (!(distance > 0) || !seconds) { result.innerHTML = '<p class="error-text">Enter a valid distance and goal time.</p>'; return; }
    const pace = seconds / distance;
    const equivalents = [5, 10, 21.0975, 42.195].map((km) => ({ km, sec: seconds * Math.pow(km / distance, 1.06) }));
    const splits = [];
    for (let km = 1; km <= distance; km += 1) splits.push({ label: `${km} km`, sec: pace * km });
    for (let km = 5; km < distance; km += 5) splits.push({ label: `${km} km`, sec: pace * km });
    const uniqueSplits = [...new Map(splits.sort((a,b) => a.sec-b.sec).map((s) => [s.label, s])).values()];
    const nearestType = distance < 7.5 ? "5k" : distance < 15 ? "10k" : distance < 31 ? "half_marathon" : "marathon";
    const current = state.racePredictions.find((r) => r.race_type === nearestType);
    const status = !current?.predicted_time_seconds ? "There is not enough recent activity data to assess this goal." : seconds >= current.predicted_time_seconds * 1.08 ? "This goal is within range of the current activity based estimate." : seconds >= current.predicted_time_seconds * .95 ? "This goal looks ambitious compared with the current activity based estimate." : "This goal is currently unsupported by the available estimate.";
    result.innerHTML = `<div class="calc-summary"><strong>Required pace: ${formatPace(pace)}</strong><span>Goal finish: ${formatDuration(seconds)}</span></div><h4 class="mt">Equivalent times (Riegel 1.06)</h4><div class="list mt">${equivalents.map((e) => `<div class="list-item">${e.km < 6 ? "5K" : e.km < 15 ? "10K" : e.km < 31 ? "Half marathon" : "Marathon"}: <strong>${formatDuration(e.sec)}</strong></div>`).join("")}</div><h4 class="mt">Race splits</h4><div class="split-table-wrap"><table class="split-table"><thead><tr><th>Mark</th><th>Cumulative time</th></tr></thead><tbody>${uniqueSplits.map((s) => `<tr><td>${s.label}</td><td>${formatDuration(s.sec)}</td></tr>`).join("")}</tbody></table></div>`;
    document.getElementById("calc-feasibility").innerHTML = `<p>${status}</p><small class="muted">This comparison is indicative, not a promise or coaching assessment. Current comparison confidence: ${current?.confidence || "insufficient data"}.</small>`;
  };
  document.getElementById("calc-run").onclick = calculate;
  document.getElementById("calc-distance").onchange = (e) => document.getElementById("calc-custom-wrap").classList.toggle("hidden", e.target.value !== "custom");
}

async function loadCalendar(preferredPlanId = null) {
  const plans = await api("/api/v1/training-plans");
  state.plans = plans;
  const sel = document.getElementById("calendar-plan-select");
  const selectedPlanId = preferredPlanId || sel.value;
  sel.innerHTML = plans.map((p) => `<option value="${p.id}">${escapeHtml(p.race_name || "Race training")} · ${p.status === "active" ? "Active" : formatEffortName(p.status)}</option>`).join("");
  const container = document.getElementById("calendar-container");
  document.getElementById("btn-delete-plan").disabled = plans.length === 0;
  document.getElementById("btn-match-workouts").disabled = plans.length === 0;
  if (!plans.length) {
    container.innerHTML = `<div class="card"><p class="muted">No training plans yet. Create a race and generate a plan.</p></div>`;
    return;
  }
  sel.value = plans.some((p) => String(p.id) === selectedPlanId) ? selectedPlanId : String(plans[0].id);
  const plan = plans.find((p) => String(p.id) === sel.value) || plans[0];
  const workouts = plan.weeks.flatMap((week) => week.workouts);
  const byDate = new Map();
  workouts.forEach((workout) => {
    const sessions = byDate.get(workout.scheduled_date) || [];
    sessions.push(workout);
    byDate.set(workout.scheduled_date, sessions);
  });
  const toDate = (iso) => new Date(`${iso}T00:00:00`);
  const isoDate = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const mondayOf = (d) => {
    const monday = new Date(d);
    monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
    monday.setHours(0, 0, 0, 0);
    return monday;
  };
  const workoutCard = (wk) => `
    <article class="calendar-workout ${escapeHtml(wk.intensity)} ${wk.status === "completed" ? "completed" : ""}">
      <div class="workout-card-heading"><span class="session-kind ${escapeHtml(wk.intensity)}">${escapeHtml(formatEffortName(wk.workout_type || wk.intensity))}</span><span class="workout-status">${wk.status === "completed" ? "Completed" : "Planned"}</span></div>
      <h4>${escapeHtml(wk.title)}</h4>
      <div class="session-stats">
        <div><span>${wk.workout_type === "strength" ? "Session" : "Distance"}</span><strong>${wk.workout_type === "strength" ? "Strength" : `${wk.target_distance_km ?? 0} km`}</strong></div>
        <div><span>Time</span><strong>${wk.target_duration_minutes ? `${wk.target_duration_minutes} min` : "—"}</strong></div>
        <div><span>${wk.workout_type === "strength" ? "Focus" : "Target pace"}</span><strong>${wk.workout_type === "strength" ? "Strength" : wk.target_pace_min_sec_km != null ? formatPaceRange(wk.target_pace_min_sec_km, wk.target_pace_max_sec_km) : "By effort"}</strong></div>
      </div>
      ${wk.main_set ? `<div class="workout-main-set">${escapeHtml(wk.main_set)}</div>` : `<span class="calendar-detail">${escapeHtml(wk.objective)}</span>`}
      ${wk.warmup || wk.recovery_intervals || wk.cooldown ? `<details class="workout-details"><summary>Session details</summary>${wk.warmup ? `<div><b>Warm-up</b> ${escapeHtml(wk.warmup)}</div>` : ""}${wk.recovery_intervals ? `<div><b>Recovery</b> ${escapeHtml(wk.recovery_intervals)}</div>` : ""}${wk.cooldown ? `<div><b>Cool-down</b> ${escapeHtml(wk.cooldown)}</div>` : ""}</details>` : ""}
      ${wk.workout_type !== "rest" ? `<button class="btn ${wk.status === "completed" ? "secondary" : "primary"} small" onclick="markWorkoutDone(${wk.id}, '${wk.status === "completed" ? "planned" : "completed"}')">${wk.status === "completed" ? "Undo done" : "Mark done"}</button>` : ""}
    </article>`;
  const dayCell = (day, inMonth = true, activeDay = false) => {
    const key = isoDate(day);
    const sessions = byDate.get(key) || [];
    const isToday = isoDate(day) === isoDate(today);
    return `<div class="calendar-day ${inMonth ? "" : "outside-month"} ${activeDay ? "active-day" : ""}"><div class="calendar-day-number"><span>${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][(day.getDay() + 6) % 7]}</span><strong>${day.getDate()}</strong>${isToday ? "<i>Today</i>" : ""}${sessions.length ? `<b class="day-dot ${sessions.every((item) => item.status === "completed") ? "done" : ""}"></b>` : ""}</div>${sessions.length ? sessions.map(workoutCard).join("") : `<div class="rest-day">Rest &amp; recover</div>`}</div>`;
  };
  const weekdays = `<div class="calendar-weekdays">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => `<div>${d}</div>`).join("")}</div>`;
  const dates = [...byDate.keys()].map(toDate).sort((a, b) => a - b);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const weekStarts = [...new Set(dates.map((d) => isoDate(mondayOf(d))))].sort();
  const monthStarts = [...new Set(dates.map((d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`))].sort();
  const chooseIndex = (keys, currentKey) => {
    const exact = keys.indexOf(currentKey);
    if (exact >= 0) return exact;
    const upcoming = keys.findIndex((key) => key >= currentKey);
    return upcoming >= 0 ? upcoming : Math.max(0, keys.length - 1);
  };
  const baseIndex = state.calendarMode === "week"
    ? chooseIndex(weekStarts, isoDate(mondayOf(today)))
    : chooseIndex(monthStarts, `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-01`);
  const periodCount = state.calendarMode === "week" ? weekStarts.length : monthStarts.length;
  if (state.calendarMode === "week") {
    const index = Math.max(0, Math.min(weekStarts.length - 1, baseIndex + state.calendarOffset));
    const start = toDate(weekStarts[index]);
    const cells = Array.from({ length: 7 }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return dayCell(d); }).join("");
    const weekDates = Array.from({ length: 7 }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d; });
    const weekInfo = plan.weeks.find((week) => isoDate(mondayOf(toDate(week.start_date))) === weekStarts[index]);
    const activeDate = weekDates.find((d) => byDate.has(isoDate(d))) || weekDates[0];
    const weekStrip = weekDates.map((d) => `<div class="week-strip-day ${isoDate(d) === isoDate(activeDate) ? "selected" : ""} ${byDate.has(isoDate(d)) ? "has-session" : ""}"><span>${["M", "T", "W", "T", "F", "S", "S"][(d.getDay() + 6) % 7]}</span><strong>${d.getDate()}</strong><i></i></div>`).join("");
    container.innerHTML = `<div class="week-agenda"><section class="week-overview"><div class="week-greeting"><div><span>YOUR TRAINING PLAN</span><h3>${escapeHtml(plan.race_name || "Race training")}</h3></div><span class="week-count">WEEK ${index + 1}</span></div><div class="week-strip">${weekStrip}</div><div class="week-caption"><strong>Week ${index + 1}</strong><span>${weekDates[0].toLocaleDateString(undefined, { month: "short", day: "numeric" })} – ${weekDates[6].toLocaleDateString(undefined, { month: "short", day: "numeric" })}</span></div></section><section class="week-session-list"><div class="session-list-heading"><div><span>THIS WEEK</span><h3>Training agenda</h3><p class="muted small">${escapeHtml(weekInfo?.notes || "")}</p></div><span class="session-count">${weekDates.reduce((n, d) => n + (byDate.get(isoDate(d)) || []).length, 0)} sessions</span></div>${weekDates.map((d) => { const sessions = byDate.get(isoDate(d)) || []; return `<div class="agenda-row ${sessions.length ? "" : "agenda-rest"}"><div class="agenda-date"><span>${["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][(d.getDay() + 6) % 7]}</span><strong>${d.toLocaleDateString(undefined, { month: "short", day: "numeric" })}</strong></div><div class="agenda-content">${sessions.length ? sessions.map(workoutCard).join("") : `<div class="rest-card"><span class="rest-icon">✦</span><div><strong>Rest and recover</strong><small>Take it easy today. Recovery is part of training.</small></div></div>`}</div></div>`; }).join("")}</section></div>`;
  } else {
    const index = Math.max(0, Math.min(monthStarts.length - 1, baseIndex + state.calendarOffset));
    const start = toDate(monthStarts[index]);
    const firstDay = new Date(start.getFullYear(), start.getMonth(), 1);
    const daysInMonth = new Date(start.getFullYear(), start.getMonth() + 1, 0).getDate();
    const blanks = (firstDay.getDay() + 6) % 7;
    const monthDays = Array.from({ length: daysInMonth }, (_, i) => new Date(start.getFullYear(), start.getMonth(), i + 1));
    const monthWeeks = [];
    let currentWeek = Array(blanks).fill(null);
    monthDays.forEach((day) => { currentWeek.push(day); if (currentWeek.length === 7) { monthWeeks.push(currentWeek); currentWeek = []; } });
    if (currentWeek.length) monthWeeks.push([...currentWeek, ...Array(7 - currentWeek.length).fill(null)]);
    const weeks = monthWeeks.map((days) => {
      const dailyCards = days.map((d) => { if (!d) return '<div class="mobile-month-day empty"></div>'; const sessions = byDate.get(isoDate(d)) || []; return `<div class="mobile-month-day"><div class="mobile-day-date"><span>${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][(d.getDay() + 6) % 7]}</span><strong>${d.getDate()}</strong>${sessions.length ? '<i class="day-dot"></i>' : ""}</div>${sessions.length ? sessions.map(workoutCard).join("") : '<span class="mobile-rest">Rest</span>'}</div>`; }).join("");
      const desktopCells = days.map((d) => d ? dayCell(d) : '<div class="calendar-day outside-month"></div>').join("");
      return `<div class="month-week-row"><div class="month-mobile-week">${dailyCards}</div><div class="month-desktop-week">${desktopCells}</div></div>`;
    }).join("");
    container.innerHTML = `<div class="card calendar-period"><h3>${start.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</h3><div class="calendar-weekdays">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => `<div>${d}</div>`).join("")}</div>${weeks}</div>`;
  }
  document.getElementById("cal-prev").disabled = baseIndex + state.calendarOffset <= 0;
  document.getElementById("cal-next").disabled = baseIndex + state.calendarOffset >= periodCount - 1;
}

window.markWorkoutDone = async (id, status) => {
  await api(`/api/v1/training-plans/workouts/${id}`, { method: "PATCH", body: { status } });
  showBanner(status === "completed" ? "Workout marked completed." : "Workout returned to planned status.");
  await loadCalendar();
};

async function loadRaces() {
  const [races, plans] = await Promise.all([api("/api/v1/races"), api("/api/v1/training-plans")]);
  document.getElementById("races-list").innerHTML = races.length
    ? races.map((r) => {
      const plan = plans.find((p) => p.race_id === r.id);
      return `
      <div class="list-item race-plan-item" data-race-id="${r.id}">
        <strong>${escapeHtml(r.name)}</strong> (${formatEffortName(r.race_type)} · ${(r.distance_meters / 1000).toFixed(r.distance_meters % 1000 ? 1 : 0)} km · ${r.race_date} · Priority ${r.priority})<br/>
        ${r.target_time_seconds ? `<span class="muted small">Goal ${formatDuration(r.target_time_seconds)} · ${formatPace(r.target_time_seconds / (r.distance_meters / 1000))}</span><br/>` : ""}
        <span class="muted small">${escapeHtml(r.preparation_assessment)}</span>
        <div class="plan-options row mt">
          <label>Runs per week <select class="plan-run-days" aria-label="Runs per week for ${escapeHtml(r.name)}"><option value="3">3 days</option><option value="4">4 days</option><option value="5">5 days</option></select></label>
          <label class="row"><input class="plan-strength" type="checkbox" style="width:auto" /> Add strength on easy-run days</label>
        </div>
        <div class="row mt">
          <button class="btn primary small" onclick="generatePlan(${r.id}, this.closest('.race-plan-item'))">${plan ? "Update Plan" : "Generate Plan"}</button>
          ${plan ? `<button class="btn danger small" onclick="deletePlanById(${plan.id})">Remove Plan</button>` : ""}
          <button class="btn secondary small" onclick="deleteRace(${r.id})">Delete</button>
        </div>
      </div>
    `;
    }).join("")
    : `<p class="muted">No target races yet.</p>`;
}

window.generatePlan = async (raceId, card) => {
  const runDays = Number(card?.querySelector(".plan-run-days")?.value || 3);
  const includeStrength = Boolean(card?.querySelector(".plan-strength")?.checked);
  const plan = await api("/api/v1/training-plans/generate", { method: "POST", body: { race_id: raceId, run_days_per_week: runDays, include_strength: includeStrength } });
  showBanner(plan.version > 1 ? `Training plan updated (version ${plan.version}).` : "Training plan generated!");
  await loadCalendar(String(plan.id));
  await loadRaces();
};

window.deletePlanById = async (planId) => {
  if (!planId || !window.confirm("Remove this race plan and all its generated versions and scheduled workouts?")) return;
  try {
    await api(`/api/v1/training-plans/${planId}`, { method: "DELETE" });
    state.calendarOffset = 0;
    showBanner("Training plan removed.");
    await loadCalendar();
    await loadRaces();
  } catch (err) {
    showBanner(`Could not remove plan: ${err.message}`);
  }
};

window.deletePlan = async () => {
  const planId = document.getElementById("calendar-plan-select").value;
  return window.deletePlanById(planId);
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
    if (sec === "calculator") await loadRaceCalculator();
    if (sec === "races") await loadRaces();
    if (sec === "settings") await loadSettings();
  };
});

document.getElementById("cal-view-week").onclick = () => { state.calendarMode = "week"; state.calendarOffset = 0; loadCalendar(); };
document.getElementById("cal-view-month").onclick = () => { state.calendarMode = "month"; state.calendarOffset = 0; loadCalendar(); };
document.getElementById("cal-prev").onclick = () => { state.calendarOffset -= 1; loadCalendar(); };
document.getElementById("cal-next").onclick = () => { state.calendarOffset += 1; loadCalendar(); };
document.getElementById("calendar-plan-select").onchange = () => { state.calendarOffset = 0; loadCalendar(); };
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
document.getElementById("btn-delete-plan").onclick = window.deletePlan;

document.getElementById("race-form").onsubmit = async (e) => {
  e.preventDefault();
  const raceType = document.getElementById("race-type").value;
  const distanceMeters = raceDistanceMeters(raceType);
  const pace = Number(document.getElementById("race-target-pace").value) || null;
  const timeMinutes = Number(document.getElementById("race-target-time-minutes").value) || null;
  if (pace && timeMinutes) {
    showBanner("Enter either target pace or target finish time, not both.");
    return;
  }
  await api("/api/v1/races", {
    method: "POST",
    body: {
      name: document.getElementById("race-name").value,
      race_type: raceType,
      distance_meters: distanceMeters,
      race_date: document.getElementById("race-date").value,
      target_time_seconds: pace
        ? Math.round(pace * 60 * (distanceMeters / 1000))
        : timeMinutes ? Math.round(timeMinutes * 60) : null,
      priority: document.getElementById("race-priority").value,
    },
  });
  showBanner("Race created.");
  e.target.reset();
  await loadRaces();
};

document.getElementById("race-type").onchange = (e) => {
  const distanceKm = raceDistanceMeters(e.target.value) / 1000;
  document.getElementById("race-distance-summary").textContent = `Distance inferred from race type: ${distanceKm === 21.0975 ? "21.1" : distanceKm} km.`;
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
