"use strict";
/* The web dashboard's page script, with the PC server replaced by the Android bridge. */
(() => {
  const $ = (id) => document.getElementById(id);
  let state = null;
  let feedbackTimer = null;
  let lastLogKey = "";
  // Without the bridge (desktop preview) a fake one drives the same screens; #ok, #stalled and #dynamic.
  const bridge = window.Android || (() => {
    const demo = location.hash.slice(1);
    const now = () => Date.now() / 1000;
    const history = Array.from({length: 600}, (_, i) => ({timestamp: now() - 600 + i, hz: 120, battery_c: 33 + i / 150, capture_fps: i > 300 ? 60 : undefined, engine_running: i > 300}));
    return { request: (path) => path !== "status" ? "{}" : JSON.stringify({
      sample: {timestamp: now(), hz: 120, battery_c: 37, thermal_label: "None", engine_running: !!demo, capture_fps: demo ? 60 : undefined, video_mbps: demo ? 9.8 : undefined, audio_lag_ms: demo ? 12 : undefined, battery_percent: 71, charging: false, power_w: 6.4},
      history, recording: demo ? {active: true, health: demo === "dynamic" ? "ok" : demo, elapsed_s: 754, size_bytes: 1.52e9, file: "keephz_20261226_003000_60fps.mp4", level: 46} : {active: false},
      session: demo ? {active: true, started_at: 1, percent_120: demo === "dynamic" ? 17.2 : 100, refresh_setting: demo === "dynamic" ? 2 : 1, lowest_hz: 60, duration_s: 754, high_hz_s: demo === "dynamic" ? 130 : 754, observed_s: 754, peak_temperature_c: 37.4} : {},
      thermal: {level: "normal", limit_c: 46, hold_seconds: 20}, device: {model: "ROD2-W09", magicos: "10.0", soc: "SM8635"}, logs: [], free_bytes: 9e10}) };
  })();
  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const text = (id, value) => { $(id).textContent = value; };
  const temperature = (value) => finite(value) ? `${value.toFixed(1)} °C` : "—";
  const seconds = (value) => finite(value) ? value.toFixed(1) : "0.0";
  const duration = (value) => {
    const total = finite(value) ? Math.max(0, Math.floor(value)) : 0;
    const hh = Math.floor(total / 3600);
    const mm = Math.floor(total / 60) % 60;
    const ss = total % 60;
    return (hh ? `${String(hh).padStart(2, "0")}:` : "") + `${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
  };
  function percentage(value) {
    if (!finite(value)) return "—";
    const clamped = Math.max(0, Math.min(100, value));
    // Round down, including values just below 100: never imply perfect retention.
    return clamped === 100 ? "100%" : `${(Math.floor(clamped * 10) / 10).toFixed(1)}%`;
  }

  function feedback(message, error = false) {
    const element = $("feedback");
    clearTimeout(feedbackTimer);
    element.textContent = message;
    element.classList.toggle("error-notice", error);
    element.setAttribute("role", error ? "alert" : "status");
    element.hidden = false;
    feedbackTimer = setTimeout(() => { element.hidden = true; }, error ? 20000 : 6000);
  }


  function request(path, payload) {
    const result = JSON.parse(bridge.request(path, payload === undefined ? "" : JSON.stringify(payload)));
    if (result.failure) throw new Error(result.failure);
    return result;
  }
  const choice = (name) => document.querySelector(`input[name=${name}]:checked`).value;

  function renderLive() {
    const sample = state.sample || {};
    const hz = finite(sample.hz) ? sample.hz : null;
    const engine = sample.engine_running;
    $("hz-indicator").className = `hz-indicator ${hz === null ? "unknown" : hz >= 119 ? "good" : !engine ? "unknown" : hz >= 89 ? "warn" : "bad"}`;
    text("panel-hz", hz === null ? "—" : Math.abs(hz - Math.round(hz)) < 0.05 ? String(Math.round(hz)) : hz.toFixed(1));
    text("hz-label", hz === null ? "Waiting for a reading" : !engine ? "Not recording" : hz >= 119 ? "Holding" : "Below 120 while recording");
    const reading = (value, unit) => finite(value) ? `${value.toFixed(1)}${unit}` : "—";
    text("battery-temp", temperature(sample.battery_c));
    text("thermal-status", sample.thermal_label || "—");
    text("capture-fps", reading(sample.capture_fps, ""));
    const charge = sample.charging ? "Charging" : "Not charging";
    text("battery-level", finite(sample.battery_percent) ? `${Math.round(sample.battery_percent)}% · ${charge}` : "—");
    text("video-mbps", reading(sample.video_mbps, " Mbps"));
    text("audio-lag", reading(sample.audio_lag_ms, " ms"));
    const power = [];
    if (finite(sample.power_w)) power.push(`${sample.power_w.toFixed(1)} W`);
    if (finite(sample.current_ma)) power.push(`${Math.abs(Math.round(sample.current_ma))} mA`);
    text("battery-power", power.join(" / ") || "—");
  }

  function renderStatus() {
    const recording = state.recording || {};
    const active = !!recording.active;
    let kind = "idle", title = "Ready", detail = "Choose a quality and press Record.";
    if (active && recording.health === "ok") {
      kind = "record"; title = "Recording";
      detail = "Verified: the file is growing.";
      if (recording.clip_seconds) {
        title = "Ready for a clip";
        detail = `Tap Save clip in the notifications to keep the last ${recording.clip_seconds} seconds. ${recording.clips || 0} saved.`;
      }
    } else if (active && recording.health === "stalled") {
      kind = "error"; title = "NOT recording";
      detail = "Nothing is being written. Finish and start again.";
    } else if (active) {
      kind = "running"; title = "Checking"; detail = "Waiting for the first data on disk.";
    } else if (state.error) {
      kind = "error"; title = "Recording stopped"; detail = state.error;
    } else if (recording.last_saved) {
      title = "Saved"; detail = recording.last_saved.name;
    }
    $("status-banner").dataset.state = kind;
    text("status-title", title);
    text("status-detail", detail);
    $("error-banner").hidden = kind !== "error";
    text("error-banner", kind === "error" ? `${title}. ${detail}` : "");
    $("record-button").hidden = active;
    $("cancel-button").hidden = !active;
    $("capture-settings").disabled = active;
    text("engine-state", !active ? "Not recording" : recording.health === "ok" ? (recording.clip_seconds ? "Keeping the last seconds" : "Writing to disk") : recording.health === "stalled" ? "Not writing" : "Starting");
    $("engine-dot").className = `dot${active && recording.health === "ok" ? " running" : ""}`;
    text("control-state", active ? recording.resolution || "" : "");
    $("rec-badge").hidden = !active;
    if (active) {
      text("rec-timer", duration(recording.elapsed_s || 0));
      text("rec-size", ` · ${((recording.size_bytes || 0) / 1048576).toFixed(1)} MB`);
    }
    text("sound-level", !active ? "—" : recording.audio === false ? "Off" : recording.silent ? "Silent for a while" : `${recording.level || 0}%`);
    $("last-saved").hidden = active || !recording.last_saved;
    if (recording.last_saved) text("last-saved", `Last saved: ${recording.last_saved.name}`);
    const minutes = Math.max(0, ((state.free_bytes || 0) - 5e8) / ((Number($("bitrate").value) + 192000) / 8) / 60);
    text("space", `Room for about ${Math.floor(minutes)} minutes. Recording closes by itself under 500 MB free.`);
  }

  function renderThermal() {
    const thermal = state.thermal || {};
    const sample = state.sample || {};
    const level = thermal.level || "unknown";
    $("thermal-banner").hidden = !["warning", "critical"].includes(level);
    document.body.dataset.heat = level;
    $("thermal-banner").className = `notice thermal-banner ${level}`;
    text("thermal-title", level === "critical" ? "Too hot. Cool the device now" : "The device is heating up");
    text("thermal-message", `Battery ${temperature(sample.battery_c)}. Thermal status: ${sample.thermal_label || "unknown"}.`);
    const left = Math.max(0, Math.ceil((thermal.hold_seconds || 20) - (thermal.critical_seconds || 0)));
    text("thermal-countdown", !thermal.auto_stop ? "Automatic stop is off." : level === "critical" ? `Stops by itself in ${left} s.` : "It will stop by itself if it gets too hot.");
    $("auto-stop").checked = !!thermal.auto_stop;
    text("skin-limit", finite(thermal.limit_c) ? `${thermal.limit_c} °C` : "—");
    text("auto-stop-hint", `Ends the recording after ${thermal.hold_seconds || 20} seconds at ${thermal.limit_c || 46} °C on the battery, or at Severe thermal status.`);
  }

  // Why the panel was not at 120 Hz, when the display setting explains it.
  function rateHint(session) {
    const where = "Settings > Display > Screen refresh rate";
    const lists = parseInt(((state.device || {}).magicos || "").replace(/^MagicOS_/, ""), 10) >= 11;
    if (session.refresh_setting === 2) return `Your screen is on Dynamic, so it slows down when nothing moves. To stay at 120 Hz, choose High in ${where}.`;
    if (session.refresh_setting === 0) return `Your screen is on Standard, which is 60 Hz. To record at 120 Hz, choose High in ${where}.`;
    if (session.refresh_setting === 3) return `Your screen is on Medium, which can stay below 120 Hz. Choose High in ${where}.`;
    if (session.refresh_setting === 1 && session.lowest_hz < 61 && lists) return `Some apps stay at 60 Hz until you turn them on in ${where} > Manage apps using high refresh rate.`;
    return "";
  }

  function renderSession() {
    const session = state.session || {};
    text("session-status", session.active ? "recording" : session.started_at ? "last session" : "no session yet");
    text("session-percent", percentage(session.percent_120));
    text("session-duration", duration(session.duration_s));
    text("peak-temp", temperature(session.peak_temperature_c));
    text("session-coverage", `Measured ${seconds(session.observed_s)} s · At ≥119 Hz ${seconds(session.high_hz_s)} s`);
    const hint = session.duration_s >= 3 && session.percent_120 < 95 ? rateHint(session) : "";
    text("rate-hint", hint);
    $("rate-hint").hidden = !hint;
    $("export-button").disabled = !session.started_at;
  }

  function renderDevice() {
    const device = state.device || {};
    text("device-model", device.model || "—");
    text("device-magicos", (device.magicos || "—").replace(/^MagicOS_/, ""));
    text("device-soc", device.soc || "—");
    const doctor = state.doctor || {};
    const rows = doctor.rows || [];
    $("doctor-rows").replaceChildren(...rows.map((row) => {
      const tr = document.createElement("tr");
      for (const value of [row.label, row.verdict, row.detail]) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.append(td);
      }
      const verdict = document.createElement("span");
      verdict.className = `verdict ${row.verdict.toLowerCase()}`;
      verdict.textContent = row.verdict;
      tr.children[1].replaceChildren(verdict);
      return tr;
    }));
    $("doctor-results").hidden = !rows.length;
    $("doctor-empty").hidden = !!rows.length;
    $("doctor-report").hidden = !doctor.report;
    text("doctor-report-text", doctor.report || "");
  }

  function renderLogs() {
    const logs = state.logs || [];
    const key = JSON.stringify(logs);
    if (key === lastLogKey) return;
    lastLogKey = key;
    text("activity-log", logs.join("\n") || "Ready.");
  }

  let cursor = null;

  function palette() {
    const styles = getComputedStyle(document.documentElement);
    const color = (name) => styles.getPropertyValue(name).trim();
    return {
      chart: { muted: color("--muted"), line: color("--line"), game: color("--game"), capture: color("--capture"),
               skin: color("--skin"), battery: color("--battery"), cpu: color("--cpu") },
      panel: { ink: color("--panel-ink"), muted: color("--panel-muted"), line: color("--panel-line"), drop: color("--panel-drop") }
    };
  }

  function drawCharts() {
    const charts = window.KeepHzChart;
    if (!charts) return;
    const colors = palette();
    const history = state?.history || [];
    const now = Date.now() / 1000;
    charts.drawStrip($("refresh-strip"), history, now, colors.panel, cursor);
    charts.drawChart($("rate-chart"), history, now, colors.chart, "rates", { cursor });
    charts.drawChart($("heat-chart"), history, now, colors.chart, "heat", { cursor, limit: state?.thermal?.limit_c });
    const { readings, drops, lowest } = charts.dropSummary(history, now);
    const summary = !history.length ? "No readings yet" : !readings ? "Not capturing" : !drops ? "No drops" : `${drops} ${drops === 1 ? "drop" : "drops"}, lowest ${Math.round(lowest)} Hz`;
    if ($("strip-summary").textContent !== summary) text("strip-summary", summary);
    $("strip-summary").classList.toggle("drops", drops > 0);
    $("refresh-strip").setAttribute("aria-label", `Panel refresh rate over the last ten minutes: ${summary.toLowerCase()}`);
  }

  function describe(sample, id) {
    const when = Math.max(0, Math.round(Date.now() / 1000 - sample.timestamp));
    const ago = when < 60 ? `${when} s ago` : `${Math.floor(when / 60)} min ${when % 60} s ago`;
    const line = (label, value, unit) => finite(value) ? `${label} ${value.toFixed(unit === " Hz" ? 0 : 1)}${unit}` : null;
    const rows = id === "refresh-strip" ? [line("Panel", sample.hz, " Hz")]
      : id === "rate-chart" ? [line("Capture", sample.capture_fps, " FPS")]
      : [line("Battery", sample.battery_c, " °C")];
    return [ago, ...rows.filter(Boolean)].join("\n");
  }

  function hideTip() { cursor = null; $("chart-tip").hidden = true; drawCharts(); }

  // Pointing at one chart marks the same moment on all three.
  for (const id of ["refresh-strip", "rate-chart", "heat-chart"]) {
    const canvas = $(id);
    canvas.addEventListener("pointermove", (event) => {
      const bounds = canvas.getBoundingClientRect();
      const wanted = Date.now() / 1000 - 600 * (1 - (event.clientX - bounds.left) / bounds.width);
      const nearest = (state?.history || []).reduce((best, point) => finite(point.timestamp) && (!best || Math.abs(point.timestamp - wanted) < Math.abs(best.timestamp - wanted)) ? point : best, null);
      if (!nearest || Math.abs(nearest.timestamp - wanted) > 8) { hideTip(); return; }
      cursor = nearest.timestamp;
      const tip = $("chart-tip");
      tip.textContent = describe(nearest, id);
      tip.hidden = false;
      const left = Math.min(event.clientX + 16, window.innerWidth - tip.offsetWidth - 10);
      const up = event.clientY - tip.offsetHeight - 14;
      tip.style.transform = `translate(${left}px, ${up < 8 ? event.clientY + 18 : up}px)`;
      drawCharts();
    });
    canvas.addEventListener("pointerleave", hideTip);
  }


  function refresh() {
    try { state = request("status"); } catch (error) { feedback(error.message, true); return; }
    renderLive(); renderStatus(); renderThermal(); renderSession(); renderDevice(); renderLogs(); drawCharts();
  }

  const settings = () => ({ fps: Number(choice("fps")), bitrate: Number($("bitrate").value), height: Number(choice("height")), codec: choice("codec") });
  const clipSeconds = () => Number(choice("clip") === "custom" ? $("clip-seconds").value : choice("clip"));
  // The clip waits in memory, at most 400 MB: the same sum as RecorderService.
  const longestClip = () => Math.floor(4e8 / ((Number($("bitrate").value) + 192000) / 8 * 1.25)) - 3;
  function summary() {
    const { fps, bitrate, height } = settings();
    const sound = choice("audio-mode");
    const voice = $("voice").checked;
    const clips = choice("keep") === "clips";
    const gb = (bitrate + (sound === "off" && !voice ? 0 : 192000)) * 3600 / 8 / 1e9;
    text("bitrate-value", `${bitrate / 1e6} Mbps`);
    text("video-summary", `${height ? height + "p" : "Native resolution"} at ${fps} FPS, ${sound === "off" ? (voice ? "only your voice" : "no sound") : voice ? "with sound and your voice" : "with sound"}. ${clips ? `About ${Math.max(1, Math.round(gb * 1000 / 3600 * clipSeconds()))} MB per clip` : `About ${gb.toFixed(1)} GB per hour`}.`);
    $("clip-options").hidden = !clips;
    $("clip-custom").hidden = choice("clip") !== "custom";
    text("clip-limit", `At this picture quality, up to ${longestClip()} seconds.`);
    $("split-options").hidden = clips;
  }
  function syncAudioMode() {
    const sound = choice("audio-mode");
    $("audio-single").hidden = sound !== "single";
    $("audio-all-hint").hidden = sound !== "all";
  }
  function syncPreset() {
    const key = `${choice("fps")}:${$("bitrate").value}`;
    for (const preset of document.querySelectorAll("input[name=preset]")) preset.checked = preset.value === key;
  }
  const RADIOS = ["keep", "clip", "audio-mode", "fps", "height", "split", "codec"];
  const FIELDS = ["bitrate", "audio-gain", "game-package", "clip-seconds"];
  function save() {
    localStorage.setItem("settings", JSON.stringify(Object.fromEntries([...RADIOS.map((n) => [n, choice(n)]), ...FIELDS.map((n) => [n, $(n).value]), ["voice", $("voice").checked]])));
  }
  function load() {
    const saved = JSON.parse(localStorage.getItem("settings") || "{}");
    for (const name of RADIOS) {
      const input = document.querySelector(`input[name=${name}][value="${saved[name]}"]`);
      if (input) input.checked = true;
    }
    for (const name of FIELDS) if (saved[name] !== undefined) $(name).value = saved[name];
    $("voice").checked = saved.voice === true;
    syncAudioMode(); syncPreset(); summary();
  }

  $("record-button").addEventListener("click", () => {
    const { fps, bitrate, height, codec } = settings();
    const gain = Number($("audio-gain").value);
    const single = choice("audio-mode") === "single";
    const app = $("game-package").value.trim();
    if (!Number.isInteger(bitrate) || bitrate < 1e6 || bitrate > 1e8) return feedback("Enter a bitrate from 1,000,000 to 100,000,000 bits per second.", true);
    if (!(gain >= -24 && gain <= 24)) return feedback("Enter an audio gain from -24 to +24 dB.", true);
    if (single && !app) return feedback("Choose an app, or switch to all device audio.", true);
    const clips = choice("keep") === "clips";
    if (clips && !(Number.isInteger(clipSeconds()) && clipSeconds() >= 5 && clipSeconds() <= longestClip())) return feedback(`Choose a clip from 5 to ${longestClip()} seconds, or lower the picture quality.`, true);
    request("record", { fps, bitrate, height, codec, audio: choice("audio-mode") !== "off", voice: $("voice").checked, split: Number(choice("split")), clip: clips ? clipSeconds() : 0, audio_gain_db: gain, game_package: single ? app : "" });
  });
  $("cancel-button").addEventListener("click", () => { request("finish"); setTimeout(refresh, 300); });
  $("doctor-button").addEventListener("click", () => { try { request("doctor", settings()); refresh(); } catch (error) { feedback(error.message, true); } });
  document.querySelectorAll("input[name=preset]").forEach((preset) => preset.addEventListener("change", () => {
    const [fps, bitrate] = preset.value.split(":");
    document.querySelector(`input[name=fps][value="${fps}"]`).checked = true;
    $("bitrate").value = bitrate;
    summary();
    save();
  }));
  document.querySelectorAll("#capture-settings input:not([name=preset])").forEach((input) => input.addEventListener("input", () => { syncAudioMode(); syncPreset(); summary(); save(); }));
  $("refresh-apps").addEventListener("click", () => {
    const result = request("apps");
    $("usage-access").hidden = !!result.usage_access;
    $("app-list").replaceChildren(...result.apps.map((app) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "app-option";
      button.textContent = `${app.label} — ${app.package}`;
      button.addEventListener("click", () => { $("game-package").value = app.package; $("app-list").hidden = true; save(); });
      return button;
    }));
    $("app-list").hidden = false;
  });
  $("usage-access").addEventListener("click", () => request("usage-access"));
  $("open-folder").addEventListener("click", () => request("open-folder"));
  $("auto-stop").addEventListener("change", () => { request("settings", { auto_stop: $("auto-stop").checked }); refresh(); });
  $("export-button").addEventListener("click", () => {
    try { const result = request("export"); feedback(`Session exported: ${result.path} (${result.rows} rows).`); }
    catch (error) { feedback(error.message, true); }
  });

  window.addEventListener("resize", drawCharts);
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawCharts);
  load();
  refresh();
  setInterval(refresh, 1000);
})();
