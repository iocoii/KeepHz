# Local capture workspace

KeepHz includes a browser dashboard for device setup, capture controls and live telemetry. It uses Python 3.10+ and the standard library only: no Python packages, frontend build or hosted assets.

Start it from the repository with `python -m tools.keephz_ui` (or `python3` where appropriate). Linux also supports `./scripts/keephz.sh ui`. The launcher opens `http://127.0.0.1:8120`; `--no-browser` leaves opening the browser to you, and `--port 8121` changes the port. Bindings other than localhost require an explicit `--host`.

Keep the server running while using the page. Closing it finishes its active preview/record task but leaves the device engine running. Use **Stop engine** before exiting to restore device settings. Automatic thermal stop operates only while this server is running and receiving device readings. Its setting is off on every server startup.

## First connection

**Getting started** updates automatically for missing ADB, no device, unauthorized, offline and multiple devices. On HONOR:

1. Open **Settings > About device**, then tap **Build number** seven times.
2. Open **Settings > System & updates > Developer options**. Enable **USB debugging** and **Allow ADB debugging in charge only mode**.
3. Connect a USB data cable, unlock the device and tap **Allow** on the debugging popup.

If ADB is missing, the launcher downloads it for you, or install Android platform-tools. With several devices connected, disconnect the others or set `ADB_SERIAL` before launching the dashboard.

## Readings and polling cost

The dashboard separates physical **Panel Hz**, rendered **Game FPS** and encoded **Capture FPS**. A still screen normally produces fewer encoded frames. This alone does not indicate a capture failure.

- **Fast probe, every 2 seconds:** SurfaceFlinger panel mode, foreground package layer discovery and `--latency`, plus the last 8 KiB of the engine log. Layer discovery and latency run inside the same `adb shell` invocation; shell variables keep names containing spaces, parentheses, `#`, `/`, apostrophes and other punctuation intact. Package matches prefer a SurfaceView, then a BLAST layer, then another matching layer.
- **Slow probe, every 8 seconds:** `dumpsys thermalservice`, `dumpsys battery`, optional battery current/voltage sysfs files, foreground activity and process list. The first probe includes both sets; subsequent fast probes reuse the slow readings and foreground package. Switching apps or stopping externally can therefore take up to one slow interval to appear. Device errors and control completion invalidate the cache. ADB device selection is checked each cycle; metadata is read when the selected device changes. An unavailable panel reading adds a `dumpsys display` fallback.

This replaces the previous full probe every second, reducing full thermal/battery/activity/process queries by about eightfold. No device runtime/cost measurement was possible during development; the split avoids assuming the full probe is cheap. Disconnects retry with backoff up to 15 seconds.

Game FPS uses valid `actualPresent` timestamps from SurfaceFlinger: discard zero/INT64_MAX rows and duplicate timestamps, take the most recent window of at most one second, then calculate `(frames - 1) / duration`. Worst game frame is the largest consecutive frame interval in that window. Empty, denied or insufficient latency data is **Unknown**, never zero. The measure describes the selected foreground surface's presentation pacing; layer naming and timing availability vary by firmware. Switching to a system screen measures that foreground app rather than a hidden game.

The engine's latest `A/V Active` log line supplies capture FPS, video Mbps and audio delay. Client counts come from its latest `Clients` line. Windows reads the bounded host log `logs/keephz.log`, because its launcher redirects engine stdout there; other platforms use `/data/local/tmp/keephz.log`. These are latest reported engine statistics and can lag, including after a client disconnect.

HAL temperatures come only from **Current temperatures from HAL**, excluding cached values and thresholds. Skin/battery use their HAL types; CPU (type 0) and GPU (type 1) show each type's maximum sensor reading. Battery temperature falls back to `dumpsys battery`. CPU/GPU junction temperatures normally exceed skin temperature and do not use the skin warning thresholds. The session peak remains the maximum observed skin/battery temperature, preserving its existing meaning.

Battery reports charge percentage, charging status, signed current in mA and absolute electrical power in W when `current_now` (µA) and `voltage_now` (µV) are readable. Current sign is device dependent; power is battery-side magnitude, not charger input power. Unreadable measurements stay unknown. Android battery status distinguishes charging from full/not charging; the UI reports that status independently of power/current.

The ten-minute chart has a legend for panel Hz, game/capture FPS, skin, battery, CPU and GPU; rate and temperature axes are separate. Missing values leave gaps. The chart model and canvas drawing live in a separate file, `tools/keephz_ui/chart.js`: gaps are split into segments, and a segment with a single sample is drawn as a dot rather than a line stretched across the plot, so zero-sample, one-sample and gapped histories produce no artefacts. A single last value is marked at its time. The interface follows your system's existing light/dark theme.

## Heat protection

All thresholds live in `tools/keephz_ui/monitor.py`: skin **43 °C** warns, skin **46 °C** is critical, Android **Light/Moderate** warns and **Severe or higher** is critical. A warning banner recommends reducing capture FPS and bitrate, unplugging the charger, using a fan and lowering brightness. These conservative dashboard thresholds are not a claim about hardware safety limits; a previous 30-minute benchmark with a fan reached 46.1 °C skin temperature.

**Stop capture automatically at critical temperature** is explicit and **off by default**. When enabled, at least **20 consecutive seconds** of critical thermal readings while capture is running invoke the existing Stop action and write the reason to the activity log. Only newly sampled slow readings advance the timer; cached fast readings do not. At the default eight-second HAL cadence, a sustained condition normally stops on the fourth critical observation, about 24 seconds after the first. A reading gap over 12 seconds, unknown/noncritical readings, stopped/unknown capture or a disconnected device reset the timer. This prevents old readings from being counted as continued overheating. Preview/record is finished first through the existing cancellation path, then the engine is stopped. The log reports command success or failure.

## Quality, audio and controls

Choose capture quality with accessible preset cards before starting capture:

| Preset card | Capture FPS | Video bitrate |
| --- | ---: | ---: |
| Cool (long sessions, lowest heat) | 30 | 4 Mbps |
| Balanced (recommended) | 60 | 10 Mbps |
| Max (short clips, high heat) | 120 | 30 Mbps |

**Advanced** retains the raw 30/60/120 FPS fields, the 1–100 Mbps bitrate field and an audio gain field from **−24 to +24 dB** (applied before the AAC encoder on the post-volume playback tap, with hard clamping). Presets reduce capture load; they do not guarantee a particular game FPS or temperature. Changing controls affects the next start, so stop and restart to apply a lower capture profile.

**Audio source & app target** has two modes. **All device audio** is the default: it captures every app's playback and needs no package. **Single app (isolated audio)** isolates one application: the page offers **Use app currently open on device** (enabled when the foreground package is known), **Show recent and running apps** (which reads `GET /api/apps` and lists recent tasks plus running processes), and a package text field with placeholder `com.example.game`. The server validates package syntax (`com.example.game` style) before invoking anything. The selected package supplies the playback audio UID, the Android game-mode FPS intervention and the HONOR game grant; when the UID cannot be found the engine keeps its all-apps audio fallback (`-1`). No game package is preselected, and **All device audio** mode rejects a package instead of silently using one.

The card also shows a foreground-app badge when a valid package is currently open on the device. **Start engine**, **Stop engine**, **Preview** and **Record** delegate to the existing launchers. Start capture before previewing/recording; those actions do not start the engine. Preview uses an external player and recording needs FFmpeg. The browser **Tablet screen** view also needs FFmpeg: it decodes the stream the engine already sends, as one more reader next to OBS, so it never starts a second capture, encoder or MediaProjection on the device. Only one task runs at once. **Finish current task** finishes the running preview or record; **Stop engine** also stops capture. The action payload sends `audio_mode` and `audio_gain_db` only for actions that start capture (`start`, `preview`, `record`); **Stop**, **Finish** and **Run doctor** do not require (or send) a single-app package, even when that mode is selected in the form. Output appears in the activity log.

## Clear state, screen view and recordings

A status banner at the top of the page always says what KeepHz is doing: **KeepHz is idle**, **Capture engine running**, **Preview open**, **Recording** with file and size, **command in progress**, or the last error with a hint. When the engine is stopped, **Preview** and **Record** are disabled with an explanation, because they attach to the running engine and do not start it. **Stop engine** disables itself while a preview or recording is still finishing.

**Tablet screen** shows the device screen inside the page. It reads the unified stream the engine already produces, through one more reader like OBS or Preview; it does not start another capture on the tablet. Turn it on with **Show tablet screen** while the engine is running. Frames are refreshed a few times per second; the reader closes when you hide the view, stop the engine, or close the dashboard. It requires FFmpeg on the PC.

The **Recordings folder** row displays the real recordings directory as resolved by the server (never a path supplied by the browser) and has an **Open folder** button. `POST /api/open-folder` accepts an empty JSON object only, requires the same Host and Origin checks as every other route, and opens only the configured `recordings/` directory; a client path in the body or query string is rejected. Record writes `keephz_<date>_<time>_<fps>fps.mp4` there. While a recording is running, a **REC** badge shows elapsed time and the growing file size; when it finishes the page shows `Last saved: <file>`. Device metadata is cached: when the device disconnects but a model is known, the Device card shows `Last seen: <model>` instead of stale model/MagicOS/SoC fields.

## Recordings and device details

The **Recordings folder** row displays the real recordings directory as resolved by the server (never a path supplied by the browser) and has an **Open folder** button. `POST /api/open-folder` accepts an empty JSON object only, requires the same Host and Origin checks as every other route, and opens only the configured `recordings/` directory; a client path in the body or query string is rejected. While a recording is running, a **REC** badge shows elapsed time and the growing file size; when it finishes the page shows `Last saved: <file>`. Device metadata is cached: when the device disconnects but a model is known, the Device card shows `Last seen: <model>` instead of stale model/MagicOS/SoC fields.

## Compatibility and session export

**Run doctor** performs the existing read-only diagnostics and shows the full report plus a readable compatibility verdict. The device card states the current evidence: the full benchmark is on **HONOR MagicPad 2 (Snapdragon 8s Gen 3, SM8635, MagicOS 10)**; the **HONOR 200 Pro (ELP-NX9, SM8635, MagicOS 11.0.0)** has "Quick smoke test confirmed (10s capture + 120 Hz panel on MagicOS 11.0.0); full soak & frame-ID benchmark pending". The verdict rules below are:

- SM8635 + readable `EncodeVirtualTest` token: **Same platform as the tested device: very likely to work**.
- Another chip + token: **Different chip: may work, untested — please send a device report**.
- Inspected token absent (or library absent): **Not supported on this firmware**.
- Unreadable or incomplete token check: compatibility remains unknown.

Capture sessions begin when the monitor observes a running engine. Retention is time at ≥119 physical Hz divided by total capture time. Unknown intervals, including gaps longer than three seconds, stay in the denominator. The metric uses monotonic elapsed time, not sample counts. Percentages are truncated to three decimals to avoid rounding a drop up to 100%.

**Export session** saves CSV in `results/sessions/` on the server computer. Alongside time, Hz, skin/battery temperature, thermal status, foreground, engine state and session totals, columns include `game_fps`, `worst_frame_ms`, `game_layer`, `capture_fps`, `video_mbps`, `audio_lag_ms`, `cpu_c`, `gpu_c`, `battery_percent`, `charging`, `current_ma`, `power_w`, `thermal_level` and `thermal_auto_stop`. Empty cells mean unknown; slow readings are repeated until the next slow probe. The activity log records automatic stop events separately.

For OBS, add a Media Source, uncheck Local File, set Input to `tcp://127.0.0.1:12347?listen=0` and Input Format to `mpegts`. Start the engine first; audio and video share this source.

The server accepts predefined validated actions (including `audio_mode` and `audio_gain_db`), a boolean-only thermal setting, an empty-body export and an empty-body open-folder request. Host/Origin checks protect the local endpoint against unrelated websites; use the default localhost binding for normal operation. The API surface includes `GET /api/apps` (recent and running app packages plus the foreground package) and `POST /api/open-folder` (configured recordings directory only, no path from the client).

## Verification without a device

`python3 -m pytest -q -rs tests/python` currently reports **246 passed, 2 skipped**; the two skips require FFmpeg and ffprobe. The suite tests parsers against recorded HAL/battery output, realistic latency/engine fixtures, quoted layer names, cache cadence, thermal thresholds/timer resets, automatic Stop dispatch, package and audio-gain validation, all-audio vs single-app modes, the apps list, the open-folder endpoint and its cross-origin/client-path rejection, recording badge data and last-saved state, the browser screen view and its JPEG frame parsing, actionable FFmpeg errors, command forwarding, CSV and the API/SSE adapter, plus the separate `chart.js` logic under Node when available. `tests/python/fixtures/ui_fake_adb` can be copied to a temporary directory as `adb`; set `UI_FAKE_ADB_ROOT` to this repository. Its state file can simulate connection and critical-temperature states. Socket-dependent tests are skipped only when the runtime denies local binding; the in-memory HTTP adapter still runs.

A real HONOR device is required to verify firmware access to latency/sysfs sensors, polling overhead, Windows launcher behavior, the real recordings folder opener and end-to-end thermal shutdown/restoration.
