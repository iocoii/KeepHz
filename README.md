# KeepHz

**Capture and stream an HONOR device's screen and game audio without root, while the panel stays at 120 Hz.**

On MagicOS 10, starting any screen capture — the built-in recorder, scrcpy, a MediaProjection app — makes
the system drop the display from 120 Hz to 60 Hz, so the game you are recording stops running at 120 FPS.
KeepHz is a small engine that runs with adb shell permissions and captures the screen through a
virtual display that MagicOS does not treat as a capture. The panel keeps its 120 Hz mode, while the
PC receives an HEVC + AAC MPEG-TS stream it can show in OBS, record or forward. Whether the stream
carries 120 *different* images per second is a separate question — answered by measurement, not by
reading the panel's mode — and this repository now ships the test for it.

> **Status: research project, with one full benchmark and one quick smoke test.** Results below were
> measured on an HONOR MagicPad 2 (ROD2-W09, MagicOS 10.0.0, Android 16, Snapdragon 8s Gen 3 / SM8635)
> unless stated otherwise. Only the MagicPad 2 has a complete benchmark; the HONOR 200 Pro
> (ELP-NX9, SM8635, MagicOS 11.0.0) has a quick smoke test: "Quick smoke test confirmed (10s capture +
> 120 Hz panel on MagicOS 11.0.0); full soak & frame-ID benchmark pending".
>
> | Your device | What to expect |
> |---|---|
> | HONOR MagicPad 2 (ROD2-W09, SM8635, MagicOS 10) | the only device with a complete benchmark; distinct-image measurement pending |
> | HONOR 200 Pro (ELP-NX9, SM8635, MagicOS 11.0.0) | quick smoke test confirmed; full soak & frame-ID benchmark pending |
> | HONOR with another Snapdragon 8s Gen 3 chip | same chip as the tested devices: promising, untested |
> | HONOR with another chip (e.g. HONOR 200, Snapdragon 7 Gen 3) | uncertain |
> | Not HONOR / no MagicOS | not supported: the bypass relies on MagicOS internals |
>
> [`doctor`](#check-your-device) (also a button in the dashboard) tells you in a minute whether your firmware has
> the prerequisites, and a [device report](issues/new/choose) helps a lot, whatever the result.

## How it works

Three separate levers are at play, and it matters which one does what. Two are AOSP behaviour, one
is HONOR-specific, and only the last one is a guess this project made and then confirmed against the
vendor library it ships next to.

| Lever | What the source says | What KeepHz does |
|---|---|---|
| A virtual display without a requested refresh runs at 60 Hz | `VirtualDisplayAdapter.REFRESH_RATE = 60.0f`; `getRefreshRate()` returns the requested rate **or 60** ([AOSP](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/display/VirtualDisplayAdapter.java)) | `VD_REFRESH=120` builds the display from a `VirtualDisplayConfig` with `setRequestedRefreshRate(120)`; the legacy call is kept as the control arm |
| `FLAG_OWN_DISPLAY_GROUP` takes the display out of the default DisplayGroup | documented in [`DisplayManager`](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/core/java/android/hardware/display/DisplayManager.java) as grouping only — it promises nothing about refresh | flags `OWN_DISPLAY_GROUP \| AUTO_MIRROR` (2064) by default, `AUTO_MIRROR` alone (16) as the ablation |
| MagicOS locks the panel to 60 Hz while it believes a capture runs | not AOSP: AOSP's synchronized-refresh vote targets `TYPE_EXTERNAL` displays and is off by default. The vendor library carries the policy instead | the display is named `EncodeVirtualTest`; that token sits in `libagp.so` next to `g_unControlVdList`, `virtual_display_whitelist` and the log line `the virtualDisplay don't need to control` |

The third row is the one this project contributes, and you can check it on your own device instead
of trusting this README. The vendor library is not redistributed here; `doctor` pulls it from your
own firmware and reads it, or do it by hand:

```bash
adb shell 'find /system/lib64 /vendor/lib64 /system_ext/lib64 /product/lib64 -name libagp.so' \
  | tr -d '\r' | head -1 | xargs -I{} adb pull {} /tmp/libagp.so
strings /tmp/libagp.so | grep -E 'EncodeVirtualTest|unControlVdList|virtual_display_whitelist'
```

On the tested firmware that prints the token, the whitelist symbol and the log line
`the virtualDisplay don't need to control`. If it prints nothing, the firmware moved the policy and
the bypass in this repository no longer applies — which is exactly the failure `doctor` reports.

Two consequences worth stating plainly.

- **Nothing here proves 120 FPS by itself.** A 120 Hz panel plus a 60 Hz virtual display produces a
  perfectly stable 120 Hz panel and a 60 Hz capture. That is why the refresh lever above exists and
  why [`docs/EVIDENCE.md`](docs/EVIDENCE.md) measures distinct images instead of trusting a mode.
- **The remaining levers are cheap to test and are now arms of an experiment**, not claims in a
  README: `--arm refresh` (explicit refresh), `full`, `noname`, `nogroup`, `none`.

Audio is captured through an `AudioPolicy` loopback mix registered with shell permissions — the
approach scrcpy uses — so only what the device plays reaches the stream and no microphone is
involved. The default is all device playback (engine UID filter `-1`); a single application can be
isolated by matching its UID when a package is selected. Video and audio are muxed into one
MPEG-TS on TCP `12347` that several clients can attach to at once. The engine is a dex jar started
with `app_process` (see `src/com/honor/bypass/`, about 1,900 lines of Java); the reverse-engineering
notes are in [`docs/research/`](docs/research) and [`notes/`](notes).

## What has been measured

Only results backed by a log, a capture or a CSV in this repository. Device: MagicPad 2.

| Claim | Result | Evidence |
|---|---|---|
| Built-in screen recorder / stock scrcpy | panel drops to 60 Hz, game to ~60 FPS | [`results/test-matrix.md`](results/test-matrix.md) rows 3-4 |
| KeepHz capture during a match | panel stays at `activeFrameRateMode 120.00 Hz`, no synchronized-refresh votes | [`results/test-matrix.md`](results/test-matrix.md) §4.4 and §5.3; [`notes/investigation.md`](notes/investigation.md) §7 |
| Distinct images delivered by the capture | **not measured yet** (frame identity): run `./scripts/benchmark-frames.sh --arm matrix` | [`docs/EVIDENCE.md`](docs/EVIDENCE.md) |
| 30-minute session (1280×800 @ 30 FPS, 4 Mbps, USB, rear fan, brightness 131/255) | panel at 120 Hz for **86.9 %** of the run, 4 short dips to 60 Hz that recovered, game at ~120 FPS, skin max 46.1 °C, valid 30-min MKV | [`results/BENCHMARK_20260831_213124.md`](results/BENCHMARK_20260831_213124.md) |
| Same session without the fan, over Wi-Fi | **failed**: persistent 90 Hz after thermal throttling | [`results/BENCHMARK_20260831_200607.md`](results/BENCHMARK_20260831_200607.md) |
| A/V sync in the stream | median offset between −0.2 ms and +0.1 ms across the measured USB and Wi-Fi runs, 0 continuity errors | [`results/test-matrix.md`](results/test-matrix.md) §5.2; [`notes/ab-888dd17-vs-b6e2fe9.md`](notes/ab-888dd17-vs-b6e2fe9.md) |
| No microphone in the audio track | silent apps give exactly zero samples, the game gives real stereo (L/R correlation 0.92) | [`results/test-matrix.md`](results/test-matrix.md) §4 |
| Late join (a client attaches mid-stream) | gate on: 3/3 clean starts, gate off: 0/3 | [`notes/ab-gate-off-vs-on-join.md`](notes/ab-gate-off-vs-on-join.md) |

## Known limits

- **One complete benchmark, one quick smoke test.** The HONOR MagicPad 2 has the only full benchmark. The
  HONOR 200 Pro (ELP-NX9, SM8635, MagicOS 11.0.0) has a quick smoke test confirmed (10 s capture + 120 Hz
  panel on MagicOS 11.0.0); its full soak and frame-ID benchmark are pending. No other device or firmware
  result is claimed.
- **One device, two firmware generations.** The `EncodeVirtualTest` whitelist is a MagicOS implementation
  detail: an update can remove it and the bypass stops working. The chip matters too: the bypass was found
  and verified on the Snapdragon 8s Gen 3, and the 60 Hz behaviour also depends on the MagicOS version, so
  the same chip on another MagicOS is not a guarantee.
- **The current engine is a release candidate.** On 23/10/2026 two encoder strategies were merged (IDR every
  2 s + late-join gate). It builds and the muxer tests pass, but it has not been re-measured on the device yet.
  The last device-validated build before that merge was the unified baseline candidate. Details:
  [`docs/ENGINE_CONVERGENCE.md`](docs/ENGINE_CONVERGENCE.md).
- **Frame identity is unproven.** Every frame-count number in this repository counts encoded
  pictures, not distinct pictures. Until the ablation matrix in [`docs/EVIDENCE.md`](docs/EVIDENCE.md)
  has been run on a device, the correct claim is "the panel stays at 120 Hz and the encoder emits
  120 pictures per second", not "120 real FPS are captured".
- **Long sessions are thermal-limited.** The only 30-minute pass used the light 30 FPS profile with active
  cooling. Capturing the file itself at 120 FPS / 30 Mbps works in short tests but is not suitable for long sessions.
- **The USB cable stays plugged in for control.** On this firmware MagicOS kills shell processes when USB is
  unplugged, even with wireless adb. The media can travel over Wi-Fi, but the engine's lifecycle needs USB.
- **Wireless relay to several consumers is buggy**: OBS gets audio but no video through the relay. A single
  client dialling the device directly works. Dossier: [`results/wireless-wip/`](results/wireless-wip/README.md).

## Quick start

### Download and run

1. Open [Releases](releases/latest) and download the **Windows ZIP** or **Linux tar.gz** for your PC.
2. Extract the whole archive to a folder you can write to. On your HONOR device, enable USB debugging, connect a USB data cable and accept the debugging prompt.
3. Double-click **KeepHz.cmd** (Windows) or **Start-KeepHz.sh** (Linux; allow execution if prompted). Keep the launcher window open while using the dashboard in your browser.

The release includes the compiled engine. The first launch downloads the needed tools into its own `runtime/` folder; Windows needs no Python installation. Linux needs Python 3.10+, and downloads FFmpeg when it is not already installed, for preview, recording and the browser screen view. No JDK or Android SDK is needed for a release.

Follow the [beginner's guide](docs/START_HERE.md) ([Italiano](docs/START_HERE.it.md)) for USB setup, OBS and troubleshooting.

### From source

Requirements: Linux (Windows users can use the download above),
`adb`, `ffmpeg`/`ffplay`, Python 3.10+, a JDK 21 and an Android SDK with `platforms;android-35` and
`build-tools;35.0.0`. USB debugging enabled on the device.

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
./scripts/build.sh                 # builds tools/keephz.jar (reproducible, see docs/BUILD.md)
./scripts/keephz.sh doctor      # read-only check of the connected device
./scripts/keephz.sh start 60    # engine on the device, 60 FPS capture, panel stays at 120 Hz
./scripts/keephz.sh view 60     # low-latency preview on the PC
./scripts/keephz.sh stop        # tear down and restore the device settings
```

In OBS add a **Media Source**, untick *Local file*, input `tcp://127.0.0.1:12347?listen=0`, input format
`mpegts`, hardware decoding on. Audio and video share one clock, so no manual offset is needed.

Other commands (`record`, `measure`, `wifi`, `pull`, `ui`, `status`, `config`) are listed by
`./scripts/keephz.sh` with no arguments; the Italian historical and technical guide is
[`docs/GUIDA.md`](docs/GUIDA.md), and capture details are in [`docs/UI.md`](docs/UI.md).

### Prove what it actually delivers

`measure` no longer prints an FPS and calls it a result: it decodes a recorded clip and counts how
many *different* images reached it.

```bash
./scripts/benchmark-frames.sh --arm matrix --seconds 20   # five arms, one page, one table
./tools/evidence_table.py results/frames/*.json           # arm | panel Hz | encoded fps | distinct fps
```

The script displays a Gray-coded frame counter on the device, records it through the capture path
without retiming or re-encoding, and writes `evidence.json` per arm. `--arm none` is the control
(bypass disabled); `--arm noname` and `--arm nogroup` switch off one half of the bypass each, so the
experiment shows *which* part does the work instead of just asserting that "the bypass works".
Details, thresholds and the definition of a pass: [`docs/EVIDENCE.md`](docs/EVIDENCE.md).

What the five arms answer, one variable at a time:

| Question | Arm to compare against `none` |
|---|---|
| Does the whitelisted display name lift the panel lock? | `full` |
| Does an explicitly requested 120 Hz virtual display deliver more distinct images? | `refresh` |
| Is the name doing the work, or the flags? | `noname`, `nogroup` |

A run on a second device is only comparable if it is the same five arms, same duration, same
starting temperature. If every arm fails, that is a result too: report it with the `evidence.json`
files and the device report attached.

## Dashboard

The release launcher opens it for you; from source run `./scripts/keephz.sh ui`. It is a local page on
`http://127.0.0.1:8120` that shows, while you play:

- the panel's real refresh rate and the share of capture time spent at ≥119 Hz;
- the game's real frame rate (from SurfaceFlinger) and the capture's frame rate, bitrate and audio delay;
- skin, battery, CPU and GPU temperatures, Android's thermal status, battery level and charging power;
- a 10-minute chart of all of the above, drawn by a separate canvas module (`chart.js`) that handles
  zero or one sample and gaps without artefacts.

Audio defaults to **All device audio**. The optional **Single app (isolated audio)** mode isolates one
application's playback: pick the app **currently open on the device**, choose from the recent/running app
list (`GET /api/apps`), or type its Android package name (placeholder `com.example.game`). No game is
selected by default, and selecting a package never happens implicitly.

Capture quality is chosen with accessible preset cards: **Cool 30 FPS · 4 Mbps**, **Balanced 60 FPS ·
10 Mbps** (recommended) and **Max 120 FPS · 30 Mbps**. **Advanced** keeps the raw 30/60/120 FPS, bitrate
(1–100 Mbps) and audio gain (−24 to +24 dB) fields. The **Recordings folder** row shows the real path with
an **Open folder** button (`POST /api/open-folder`, limited to the configured recordings directory and
checked with the same Host/Origin rules as the rest of the API). While recording, a **REC** badge shows
the elapsed time and file size, and after finishing the page shows `Last saved: <file>`. When the device
disconnects but a cached model is known, the Device card shows `Last seen: <model>` instead of stale
fields.

Heat is the main risk of long captures, so the dashboard warns at 43 °C skin temperature or a raised
thermal status, says what to change (lower preset, unplug the charger, add a fan), and can optionally stop
the capture by itself after 20 s at a critical level. It also has a step-by-step USB debugging guide and
the doctor verdict. The device is polled every 2 s (fast data) and 8 s (temperatures, battery). Details in
[`docs/UI.md`](docs/UI.md).

## Check your device

`./scripts/keephz.sh doctor` only reads: model, MagicOS version, SoC, the panel's refresh modes, whether
`AGPService` exists and whether your `libagp.so` contains the `EncodeVirtualTest` token. It writes a report to
`results/devices/`. Attach it to a [device report](issues/new/choose): a "doesn't work" report is as
useful as a "works" one.

## Repository map

| Path | Contents |
|---|---|
| `src/com/honor/bypass/` | the engine (virtual display, encoders, audio loopback, MPEG-TS muxer, wireless sink) |
| `scripts/` | launcher, build, benchmark and diagnostic scripts |
| `tools/` | PC-side relay, probes (`avsync_probe.py`, `audio_level.py`, `ts_diag.py`) and the dashboard under `tools/keephz_ui/` |
| `benchmark/` | the frame-ID test target (`pattern.html`) and the experiment recipe |
| `tests/` | muxer contract test (desktop JVM) and Python unit tests |
| `docs/`, `notes/`, `results/` | design decisions, investigation notes and benchmarks |
| `snapshots/` | raw `dumpsys` evidence kept locally only; it contains device identifiers and installed-app names and is never published |
| `packaging/` | release assembly, runtime manifest and bootstrap for Windows/Linux |

## Legal

MIT licensed, see [`LICENSE`](LICENSE). No third-party binaries are included
([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). This project is not affiliated with HONOR or Activision.
It does not modify the system or the game: it uses permissions that adb shell already grants. Use it on
your own device and at your own risk.
