"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const OBS_INPUT = "tcp://127.0.0.1:12347?listen=0";
  let state = null;
  let serverAvailable = false;
  let requestPending = false;
  let exporting = false;
  let settingsPending = false;
  const PACKAGE_NAME = /^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$/;
  let lastLogKey = "";
  let stream = null;
  let feedbackTimer = null;
  let screenTimer = null;
  let screenWanted = false;
  let screenLoading = false;
  let screenStopping = false;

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

  async function request(path, payload) {
    const options = { credentials: "same-origin", cache: "no-store" };
    if (payload !== undefined) {
      options.method = "POST";
      options.headers = { "Content-Type": "application/json" };
      options.body = JSON.stringify(payload);
    }
    const response = await fetch(path, options);
    let result;
    try { result = await response.json(); } catch (_) { throw new Error(`The server returned an invalid response (${response.status}).`); }
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
    return result;
  }

  function renderConnection() {
    const connected = serverAvailable && !!state?.connected;
    $("connection").className = `connection ${connected ? "connected" : "reconnecting"}`;
    text("connection-text", !serverAvailable ? "Reconnecting to server" : connected ? "Device connected" : "Waiting for device");
    const message = !serverAvailable
      ? "This page lost its local server and is trying to reconnect. Live values are paused."
      : connected ? state?.error || "" : "";
    $("error-banner").hidden = !message;
    $("error-banner").textContent = message;
    const connectionState = state?.connection_state || (state?.connected ? "connected" : "no_device");
    const setup = {
      missing_adb: ["ADB is missing", "ADB is missing. The launcher downloads it for you, or install Android platform-tools. Then follow these steps."],
      no_device: ["Looking for a device", "KeepHz needs USB debugging. You only do this once."],
      unauthorized: ["Allow USB debugging", "Your device is plugged in and waiting for permission. Unlock it and tap Allow. If nothing is on screen, unplug the cable and plug it back in."],
      offline: ["Device offline", "The device is there but does not answer. Unlock it, reconnect the cable, and check for the USB debugging prompt."],
      multiple: ["Multiple devices", "More than one Android device is plugged in. Leave only the one you want to capture."]
    };
    $("getting-started").hidden = !serverAvailable || connected;
    const [label, help] = setup[connectionState] || setup.no_device;
    text("setup-state", `${label}. This page checks by itself every few seconds.`);
    text("setup-message", help);
    const titles = { unauthorized: "Tap Allow on your device", multiple: "Too many devices", offline: "The device does not answer", missing_adb: "ADB is missing" };
    text("getting-started-title", titles[connectionState] || "Connect your HONOR");
    document.body.dataset.view = serverAvailable && !connected ? "setup" : "live";
  }

  function renderLive() {
    const sample = state?.sample || {};
    const age = finite(sample.timestamp) ? Math.max(0, Date.now() / 1000 - sample.timestamp) : null;
    const fresh = serverAvailable && state?.connected && age !== null && age < 8;
    const hz = fresh && finite(sample.hz) ? sample.hz : null;
    const engine = fresh ? sample.engine_running : null;
    // At rest MagicOS lowers the refresh by itself: below 120 is a drop only while capturing.
    $("hz-indicator").className = `hz-indicator ${hz === null ? "unknown" : hz >= 119 ? "good" : engine !== true ? "unknown" : hz >= 89 ? "warn" : "bad"}`;
    text("panel-hz", hz === null ? "—" : Math.abs(hz - Math.round(hz)) < 0.05 ? String(Math.round(hz)) : hz.toFixed(1));
    text("hz-label", hz === null ? "Waiting for a reading" : engine !== true ? "Not capturing" : hz >= 119 ? "Holding" : "Below 120 while capturing");
    text("sample-age", age === null ? "now" : !serverAvailable ? "paused" : age >= 8 ? `Last reading ${Math.floor(age)} s ago` : "now");
    text("skin-temp", fresh ? temperature(sample.skin_c) : "—");
    text("battery-temp", fresh ? temperature(sample.battery_c) : "—");
    text("thermal-status", fresh ? sample.thermal_label || (sample.thermal_status ?? "—") : "—");
    text("foreground", fresh ? sample.foreground || "—" : "—");
    $("foreground").title = fresh ? sample.foreground || "" : "";
    const reading = (value, unit, unknown = "—") => fresh && finite(value) ? `${value.toFixed(1)}${unit}` : unknown;
    text("game-fps", reading(sample.game_fps, ""));
    text("capture-fps", reading(sample.capture_fps, ""));
    text("worst-frame", reading(sample.worst_frame_ms, " ms"));
    text("cpu-temp", fresh ? temperature(sample.cpu_c) : "—");
    text("gpu-temp", fresh ? temperature(sample.gpu_c) : "—");
    const charge = sample.charging === true ? "Charging" : sample.charging === false ? "Not charging" : "Charge unknown";
    text("battery-level", fresh ? `${finite(sample.battery_percent) ? `${Math.round(sample.battery_percent)}% · ` : ""}${charge}` : "—");
    text("video-mbps", reading(sample.video_mbps, " Mbps"));
    text("audio-lag", reading(sample.audio_lag_ms, " ms"));
    const batteryPower = [];
    if (finite(sample.power_w)) batteryPower.push(`${sample.power_w.toFixed(1)} W`);
    if (finite(sample.current_ma)) batteryPower.push(`${Math.round(sample.current_ma)} mA`);
    text("battery-power", fresh && batteryPower.length ? batteryPower.join(" / ") : "—");
    const clients = sample.clients;
    text("clients", fresh && clients ? `${clients.unified ?? "?"} stream, ${clients.raw ?? "?"} raw` : "—");
  }

  function renderThermal() {
    const thermal = state?.thermal || {};
    const sample = state?.sample || {};
    const level = thermal.level || "unknown";
    const activeWarning = ["warning", "critical"].includes(level);
    $("thermal-banner").hidden = !activeWarning;
    document.body.dataset.heat = level;
    $("thermal-banner").className = `notice thermal-banner ${level}`;
    text("thermal-title", level === "critical" ? "Too hot. Cool the device now" : "The device is heating up");
    const age = finite(sample.timestamp) ? Math.max(0, Date.now() / 1000 - sample.timestamp) : Infinity;
    const stale = !serverAvailable || !state?.connected || age >= 8;
    const skin = finite(sample.skin_c) ? `Skin ${temperature(sample.skin_c)}. ` : "";
    const status = sample.thermal_label ? `Thermal status: ${sample.thermal_label}. ` : "";
    text("thermal-message", `${stale ? "Last known reading; live temperature is unavailable. " : ""}${skin}${status}${level === "critical" ? "Stop capture and let the device cool." : "Heat can reduce game performance and capture quality."}`);
    const hold = finite(thermal.hold_seconds) ? thermal.hold_seconds : null;
    const elapsed = finite(thermal.critical_seconds) ? Math.max(0, thermal.critical_seconds) : 0;
    text("thermal-countdown", thermal.auto_stop ? stale ? "Automatic stop is on, but there is no live temperature reading." : level === "critical" && hold !== null ? `Stops by itself in ${Math.max(0, Math.ceil(hold - elapsed))} s.` : "It will stop by itself if it gets too hot." : "Automatic stop is off.");
    if (!settingsPending) $("auto-stop").checked = thermal.auto_stop === true;
    $("auto-stop").disabled = !serverAvailable || settingsPending;
    const criticalSkin = finite(thermal.critical_skin_c) ? `${thermal.critical_skin_c} °C` : "the critical threshold";
    text("skin-limit", finite(thermal.critical_skin_c) ? `${thermal.critical_skin_c} °C` : "—");
    text("auto-stop-hint", `Ends the capture after ${hold === null ? "20" : hold} seconds at ${criticalSkin} on the skin, or at Severe thermal status.`);
  }

  function renderControls() {
    const control = state?.control || {};
    const available = serverAvailable && state?.connected;
    const busy = !!control.busy;
    const longTask = busy && ["preview", "record"].includes(control.action);
    const engine = available ? state.sample?.engine_running : null;
    text("engine-state", engine === true ? "Engine running" : engine === false ? "Engine stopped" : "Engine unknown");
    $("engine-dot").className = `dot${engine === true ? " running" : ""}`;
    text("control-state", longTask ? "" : busy ? `${control.action || "Command"} in progress` : control.exit_code ? `Last command failed (${control.exit_code})` : "");
    $("capture-settings").disabled = busy || requestPending;
    const foreground = state?.sample?.foreground || "";
    $("use-foreground").disabled = busy || requestPending || !available || !PACKAGE_NAME.test(foreground);
    $("refresh-apps").disabled = busy || requestPending || !available;
    const badge = $("foreground-badge");
    if (available && PACKAGE_NAME.test(foreground)) { badge.textContent = `Open now: ${foreground}`; badge.hidden = false; }
    else { badge.hidden = true; }
    for (const button of document.querySelectorAll("[data-action]")) {
      const action = button.dataset.action;
      button.disabled = requestPending || !available || busy;
      if (action === "cancel") button.disabled = requestPending || !serverAvailable || !longTask || !!control.cancelling;
      if (action === "stop" && busy) button.disabled = requestPending || !available || !!control.cancelling;
    }
    $("cancel-button").hidden = !longTask;
    // One main action at a time: start, then record, then finish.
    $("start-button").hidden = engine === true || longTask;
    $("record-button").hidden = engine !== true || longTask;
    text("cancel-button", longTask ? control.action === "record" ? "Finish recording" : "Close preview" : "Cancel current task");
    $("open-folder").disabled = !serverAvailable || requestPending;
    const session = state?.session || {};
    $("export-button").disabled = !serverAvailable || exporting || session.started_at == null;
    text("export-button", exporting ? "Exporting…" : "Export session");
    renderRecording();
    renderStatus();
  }

  /* The last useful line a failed command printed, so the reason is where the eye already is. */
  function lastLogReason() {
    const lines = (Array.isArray(state?.logs) ? state.logs : []).map((entry) => String(entry.text ?? "").trim());
    const reason = lines.reverse().find((line) => line && !line.startsWith(">") && !/finished \(exit/.test(line)) || "";
    return reason.replace(/^\[.\]\s*(\w+:\s*)?/, "").slice(0, 220);
  }

  function renderStatus() {
    const banner = $("status-banner");
    const control = state?.control || {};
    const recording = state?.recording || {};
    const sample = state?.sample || {};
    const available = serverAvailable && state?.connected;
    const busy = !!control.busy;
    const engine = available ? sample.engine_running : null;
    let kind = "idle";
    let title = "KeepHz is idle";
    let detail = "Choose a quality and press Start engine.";
    if (!serverAvailable) {
      kind = "error"; title = "Dashboard server unavailable";
      detail = "Reconnecting automatically.";
    } else if (busy && control.action === "record") {
      kind = "record"; title = "Recording";
      detail = recording.file || "Saving to the recordings folder";
    } else if (busy && control.action === "preview") {
      kind = "preview"; title = "Preview open";
      detail = "The player window on this PC shows the live stream.";
    } else if (busy) {
      kind = "running"; title = `${control.action || "Command"} in progress`;
      detail = "Wait for the command to finish before starting another action.";
    } else if (control.error) {
      kind = "error"; title = control.error;
      detail = control.hint || lastLogReason() || "Open the activity log for details.";
    } else if (engine === true) {
      kind = "running"; title = "Capture engine running";
      detail = "Ready for OBS. Press Record to save a file on this PC.";
    } else if (engine === false) {
      kind = "idle"; title = "Engine stopped";
      detail = "Choose a quality and press Start engine.";
    } else if (!available) {
      kind = "error"; title = "No device connected";
      detail = "";
    }
    banner.dataset.state = kind;
    text("status-title", title);
    text("status-detail", detail);
    // Disable Record/Preview visibly until the engine runs: they attach to it and do not start it.
    const needsEngine = action => ["preview", "record"].includes(action);
    for (const button of document.querySelectorAll("[data-action]")) {
      if (!needsEngine(button.dataset.action)) continue;
      const waiting = available && !busy && engine === false;
      button.disabled = requestPending || !available || busy || waiting;
      button.title = waiting ? "Start the engine first; Preview and Record attach to it." : "";
    }
    if (!available || busy || engine !== true || !state?.tools?.ffmpeg) {
      if (!busy) stopScreen(false);
      if (available && !busy && state?.screen?.active && !screenStopping) {
        // The engine stopped: close the browser screen reader on the server too.
        screenStopping = true;
        request("/api/screen", { active: false }).catch(() => {}).finally(() => { screenStopping = false; });
      }
    }
    renderScreen();
  }

  function renderScreen() {
    const screen = state?.screen || {};
    const available = serverAvailable && !!state?.connected;
    const engine = available ? state?.sample?.engine_running : null;
    const hasFfmpeg = !!state?.tools?.ffmpeg;
    const active = !!screen.active;
    const button = $("screen-button");
    button.disabled = requestPending || !serverAvailable || (!active && (!available || engine !== true || !hasFfmpeg));
    text("screen-button", active ? "Hide tablet screen" : "Show tablet screen");
    let status = "Off";
    let note = "";
    if (!hasFfmpeg) note = "FFmpeg is not available on this PC, so this view is off.";
    else if (!available) note = "Connect the device to view its screen.";
    else if (engine !== true && !active) note = "Start the engine first to view the tablet screen here.";
    else if (active && screen.error) { status = "Error"; note = screen.error; }
    else if (active && !screen.has_frame) { status = "Waiting for frames"; note = "Reading the existing stream; the first frame can take a few seconds."; }
    else if (active) { status = "Live"; note = "Updating a few times per second from the existing stream."; }
    text("screen-status", status);
    text("screen-note", note);
    $("screen-stage").hidden = !active;
    const image = $("screen-image");
    const empty = $("screen-empty");
    if (active && screen.has_frame) {
      image.hidden = false;
      empty.hidden = true;
    } else {
      image.hidden = true;
      empty.hidden = false;
      empty.textContent = active ? "Waiting for the first frame from the tablet..." : "Turn on the screen view to see the tablet here.";
    }
    if (active && !screenTimer) startScreenFrames();
    if (!active && screenTimer) stopScreenFrames();
  }

  function startScreenFrames() {
    if (screenTimer) return;
    screenTimer = setInterval(() => {
      const screen = state?.screen || {};
      if (!screen.active || !screen.has_frame) return;
      $("screen-image").src = `/api/screen/frame?t=${Date.now()}`;
    }, 250);
  }

  function stopScreenFrames() {
    if (screenTimer) { clearInterval(screenTimer); screenTimer = null; }
    $("screen-image").removeAttribute("src");
  }

  async function stopScreen(notifyServer = true) {
    stopScreenFrames();
    screenWanted = false;
    if (!notifyServer || !serverAvailable) return;
    try { await request("/api/screen", { active: false }); state = await request("/api/status"); render(state); }
    catch (_) { /* server unavailable: local cleanup is enough */ }
  }

  function renderRecording() {
    const recording = state?.recording || {};
    text("recordings-path", state?.recordings_dir || "—");
    const active = !!recording.active;
    $("rec-badge").hidden = !active;
    if (active) {
      text("rec-timer", duration(recording.elapsed_s || 0));
      text("rec-size", finite(recording.size_bytes) ? ` · ${(recording.size_bytes / 1048576).toFixed(1)} MB` : "");
    }
    const saved = recording.last_saved;
    const last = $("last-saved");
    if (!active && saved) { last.textContent = `Last saved: ${saved.name}`; last.hidden = false; }
    else { last.hidden = true; }
  }

  function renderSession() {
    const session = state?.session || {};
    text("session-status", session.active ? (!state?.connected || state?.sample?.engine_running == null ? "capture status unknown" : "capturing") : session.started_at != null ? "last session" : "no session yet");
    text("session-percent", percentage(session.percent_120));
    text("session-duration", duration(session.duration_s));
    text("peak-temp", temperature(session.peak_temperature_c));
    const observed = finite(session.observed_s) ? session.observed_s : 0;
    const unknown = finite(session.unknown_s) ? session.unknown_s : 0;
    const coverage = observed + unknown > 0 ? ` · Coverage ${percentage(100 * observed / (observed + unknown))}` : "";
    text("session-coverage", `Measured ${seconds(observed)} s · At ≥119 Hz ${seconds(session.high_hz_s)} s · Unknown ${seconds(unknown)} s${coverage}`);
  }

  function renderDevice() {
    const device = state?.device || {};
    const connected = serverAvailable && !!state?.connected;
    const hasDevice = !!(device.model || device.magicos || device.soc);
    text("device-status", connected ? "USB connected" : hasDevice ? "Last known device" : "Not connected");
    $("device-details").hidden = !connected;
    $("device-last-seen").hidden = connected || !hasDevice;
    if (hasDevice) text("device-last-seen", `Last seen: ${device.model || "Unknown model"}`);
    text("device-model", device.model || "—");
    text("device-magicos", (device.magicos || "—").replace(/^MagicOS_/, ""));
    text("device-soc", device.soc || "—");
    const doctor = state?.doctor || {};
    const rows = Array.isArray(doctor.rows) ? doctor.rows : [];
    const tbody = $("doctor-rows");
    tbody.replaceChildren();
    for (const row of rows) {
      const tr = document.createElement("tr");
      const label = document.createElement("td");
      label.textContent = row.label || "Check";
      const verdictCell = document.createElement("td");
      const verdict = document.createElement("span");
      const known = ["OK", "MISSING", "UNKNOWN"].includes(row.verdict) ? row.verdict : "UNKNOWN";
      verdict.className = `verdict ${known.toLowerCase()}`;
      verdict.textContent = known;
      verdictCell.append(verdict);
      const detail = document.createElement("td");
      detail.textContent = row.detail || "";
      tr.append(label, verdictCell, detail);
      tbody.append(tr);
    }
    $("doctor-results").hidden = !rows.length;
    $("doctor-empty").hidden = !!rows.length || !!doctor.report;
    $("doctor-report").hidden = !doctor.report;
    text("doctor-report-text", doctor.report || "");
    $("compatibility-verdict").hidden = !doctor.compatibility;
    text("compatibility-verdict", doctor.compatibility || "");
  }

  function renderLogs() {
    const logs = Array.isArray(state?.logs) ? state.logs : [];
    const key = JSON.stringify(logs);
    if (key !== lastLogKey) {
      const log = $("activity-log");
      const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 35;
      log.textContent = logs.length ? logs.map((entry) => entry.text ?? "").join("\n") : "Ready. Command output will appear here.";
      if (follow) log.scrollTop = log.scrollHeight;
      lastLogKey = key;
    }
    text("log-status", state?.control?.busy ? `${state.control.action || "Command"} running` : "Command output");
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
    charts.drawChart($("heat-chart"), history, now, colors.chart, "heat", { cursor, limit: state?.thermal?.critical_skin_c });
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
      : id === "rate-chart" ? [line("Game", sample.game_fps, " FPS"), line("Capture", sample.capture_fps, " FPS")]
      : [line("Skin", sample.skin_c, " °C"), line("Battery", sample.battery_c, " °C"), line("CPU", sample.cpu_c, " °C"), line("GPU", sample.gpu_c, " °C")];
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

  function render(nextState) {
    state = nextState;
    serverAvailable = true;
    renderConnection(); renderLive(); renderThermal(); renderControls(); renderSession(); renderDevice(); renderLogs(); drawCharts();
  }

  const audioMode = () => document.querySelector("input[name=audio-mode]:checked").value;
  const presets = () => Array.from(document.querySelectorAll("input[name=preset]"));
  const fpsInput = (value) => document.querySelector(`input[name=fps][value="${value}"]`);

  function syncAudioMode() {
    const single = audioMode() === "single";
    $("audio-single").hidden = !single;
    $("audio-all-hint").hidden = single;
    if (!single) $("game-package").removeAttribute("aria-invalid");
  }

  function syncPresetFromAdvanced() {
    const key = `${document.querySelector("input[name=fps]:checked").value}:${$("bitrate").value}`;
    let matched = false;
    for (const preset of presets()) {
      const selected = preset.value === key;
      preset.checked = selected;
      if (selected) matched = true;
    }
    return matched;
  }

  async function runAction(action) {
    if (requestPending) return;
    const fps = Number(document.querySelector("input[name=fps]:checked").value);
    const bitrate = Number($("bitrate").value);
    const gain = Number($("audio-gain").value);
    const single = audioMode() === "single";
    const gamePackage = $("game-package").value.trim();
    if (["start", "preview", "record"].includes(action) && (!Number.isInteger(bitrate) || bitrate < 1000000 || bitrate > 100000000)) {
      feedback("Enter a whole-number bitrate from 1,000,000 to 100,000,000 bits per second.", true);
      $("bitrate").focus();
      return;
    }
    if (["start", "preview", "record"].includes(action) && (!Number.isFinite(gain) || gain < -24 || gain > 24)) {
      feedback("Enter an audio gain from -24 to +24 dB.", true);
      $("audio-gain").focus();
      return;
    }
    if (["start", "preview", "record"].includes(action) && single && !PACKAGE_NAME.test(gamePackage)) {
      feedback("Enter an Android package name such as com.example.game, use the app currently open, or choose one from the list.", true);
      $("game-package").focus();
      return;
    }
    requestPending = true;
    renderControls();
    $("feedback").hidden = true;
    try {
      const payload = { action, fps: Number.isInteger(fps) ? fps : 60, bitrate: Number.isInteger(bitrate) && bitrate >= 1000000 && bitrate <= 100000000 ? bitrate : 10000000 };
      // Stop, cancel and doctor do not start capture: they must not require a
      // package just because the single-app mode is selected in the form.
      if (["start", "preview", "record"].includes(action)) {
        payload.audio_mode = single ? "single" : "all";
        payload.audio_gain_db = Number.isFinite(gain) ? gain : 0;
        if (single) payload.game_package = gamePackage;
      } else if (action === "stop") {
        payload.audio_mode = "all";
      }
      await request("/api/action", payload);
      const next = await request("/api/status");
      render(next);
    } catch (error) { feedback(error.message || "The command could not be started.", true); }
    finally { requestPending = false; renderControls(); }
  }

  document.querySelectorAll("[data-action]").forEach((button) => button.addEventListener("click", () => runAction(button.dataset.action)));
  for (const preset of presets()) {
    preset.addEventListener("change", () => {
      if (!preset.checked) return;
      const [fps, bitrate] = preset.value.split(":");
      if (fpsInput(fps)) fpsInput(fps).checked = true;
      $("bitrate").value = bitrate;
    });
  }
  document.querySelectorAll("input[name=fps]").forEach((input) => input.addEventListener("change", syncPresetFromAdvanced));
  $("bitrate").addEventListener("input", syncPresetFromAdvanced);
  document.querySelectorAll("input[name=audio-mode]").forEach((input) => input.addEventListener("change", syncAudioMode));
  $("use-foreground").addEventListener("click", () => {
    const foreground = state?.sample?.foreground || "";
    if (PACKAGE_NAME.test(foreground)) { $("game-package").value = foreground; feedback(`App selected: ${foreground}`); }
    else feedback("No foreground app package is available yet. Wait for a device reading or type the package name.", true);
  });
  $("refresh-apps").addEventListener("click", async () => {
    const list = $("app-list");
    $("refresh-apps").disabled = true;
    try {
      const result = await request("/api/apps");
      list.replaceChildren();
      const apps = Array.isArray(result.apps) ? result.apps.filter((entry) => PACKAGE_NAME.test(entry.package || "")) : [];
      if (!apps.length) {
        list.textContent = "No recent or running apps were reported. Type the package name instead.";
      } else {
        for (const app of apps) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "app-option";
          button.textContent = app.label ? `${app.label} — ${app.package}` : app.package;
          button.addEventListener("click", () => { $("game-package").value = app.package; feedback(`App selected: ${app.package}`); });
          list.append(button);
        }
      }
      list.hidden = false;
    } catch (error) { feedback(error.message || "Could not read the app list from the device.", true); }
    finally { $("refresh-apps").disabled = false; }
  });
  $("open-folder").addEventListener("click", async () => {
    try {
      const result = await request("/api/open-folder", {});
      feedback(`Opened recordings folder: ${result.path}`);
    } catch (error) { feedback(error.message || "Could not open the recordings folder.", true); }
  });
  $("auto-stop").addEventListener("change", async () => {
    if (settingsPending) return;
    settingsPending = true;
    const autoStop = $("auto-stop").checked;
    renderThermal();
    try {
      await request("/api/settings", { auto_stop: autoStop });
      render(await request("/api/status"));
      feedback(autoStop ? "Automatic thermal stop enabled." : "Automatic thermal stop disabled.");
    } catch (error) { feedback(error.message || "Could not update thermal protection.", true); }
    finally { settingsPending = false; renderThermal(); }
  });
  $("export-button").addEventListener("click", async () => {
    if (exporting) return;
    exporting = true; renderControls();
    try {
      const result = await request("/api/export", {});
      feedback(`Session exported: ${result.path} (${result.rows} rows).`);
    } catch (error) { feedback(error.message || "Could not export the session.", true); }
    finally { exporting = false; renderControls(); }
  });
  $("screen-button").addEventListener("click", async () => {
    if (screenLoading) return;
    screenLoading = true;
    const active = !!state?.screen?.active;
    renderScreen();
    try {
      if (active) {
        await stopScreen(true);
      } else {
        await request("/api/screen", { active: true });
        state = await request("/api/status");
        screenWanted = true;
        render(state);
      }
    } catch (error) { feedback(error.message || "Could not change the tablet screen view.", true); }
    finally { screenLoading = false; renderScreen(); }
  });
  $("copy-obs").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(OBS_INPUT); feedback("OBS input address copied."); }
    catch (_) { feedback(`Copy this OBS input address: ${OBS_INPUT}`); }
  });
  window.addEventListener("resize", drawCharts);
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawCharts);
  setInterval(() => { if (state) { renderLive(); renderThermal(); drawCharts(); } }, 1000);

  syncAudioMode();
  syncPresetFromAdvanced();
  request("/api/status").then(render).catch((error) => { renderConnection(); feedback(error.message, true); });
  stream = new EventSource("/api/events");
  stream.addEventListener("state", (event) => {
    try { render(JSON.parse(event.data)); }
    catch (_) { feedback("A live update could not be read. Waiting for the next update.", true); }
  });
  stream.onerror = () => { serverAvailable = false; renderConnection(); renderLive(); renderThermal(); renderControls(); };
  window.addEventListener("pagehide", () => stream.close());
  // Re-establish events when the browser restores this page from its back/forward cache.
  window.addEventListener("pageshow", (event) => { if (event.persisted) window.location.reload(); });
  drawCharts();
})();
