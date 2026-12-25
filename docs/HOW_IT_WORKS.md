# How it works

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
  why [`EVIDENCE.md`](EVIDENCE.md) measures distinct images instead of trusting a mode.
- **The remaining levers are cheap to test and are now arms of an experiment**, not claims in a
  README: `--arm refresh` (explicit refresh), `full`, `noname`, `nogroup`, `none`.

Audio is captured through an `AudioPolicy` loopback mix registered with shell permissions — the
approach scrcpy uses — so only what the device plays reaches the stream and no microphone is
involved. The default is all device playback (engine UID filter `-1`); a single application can be
isolated by matching its UID when a package is selected. Video and audio are muxed into one
MPEG-TS on TCP `12347` that several clients can attach to at once. The engine is a dex jar started
with `app_process` (see `src/com/honor/bypass/`, about 1,900 lines of Java); the reverse-engineering
notes are in [`docs/research/`](research) and [`notes/`](../notes).

## Which part does the work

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
Details, thresholds and the definition of a pass: [`EVIDENCE.md`](EVIDENCE.md).

What the five arms answer, one variable at a time:

| Question | Arm to compare against `none` |
|---|---|
| Does the whitelisted display name lift the panel lock? | `full` |
| Does an explicitly requested 120 Hz virtual display deliver more distinct images? | `refresh` |
| Is the name doing the work, or the flags? | `noname`, `nogroup` |

A run on a second device is only comparable if it is the same five arms, same duration, same
starting temperature. If every arm fails, that is a result too: report it with the `evidence.json`
files and the device report attached.
