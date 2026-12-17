# Frame-ID benchmark: proving how many *different* images per second survive a capture path

A capture can report 120 frames per second and still carry only 60 different pictures: the same
image repeated twice is a perfectly legal HEVC access unit. Nothing in `ffprobe`, in the encoder
log or in the panel's refresh rate tells those two cases apart. This benchmark does, because the
device itself writes a frame counter into the picture and the PC reads it back.

## What is measured, and what each number is allowed to claim

The same run produces four independent numbers. They are never interchangeable.

| Layer | Source | What it proves | What it does **not** prove |
|---|---|---|---|
| Panel refresh | `dumpsys SurfaceFlinger` `activeFrameRateMode` | the physical display mode the firmware chose | that anything new was drawn |
| Encoder output | engine log `A/V Active: N FPS` + `ffprobe -count_frames` | how many HEVC pictures were produced | that the pictures differ |
| Container timing | `ffprobe` `pts_time` | spacing and jitter of the delivered pictures | content identity |
| **Distinct source images** | `tools/frame_ids.py` on the decoded clip | **how many different images per second survived the whole chain** | nothing beyond the sampled area |

Only the last row supports a sentence like "120 FPS captured". The first three are reported next to
it so a reader can see where a number came from.

## How the counter survives capture

`benchmark/pattern.html` paints a 20-bit Gray-coded counter, 16 payload bits plus a fixed header and
trailer, in two complementary rows. Each animation frame increments the counter, so two consecutive
screen refreshes differ in exactly one bit. Gray coding is why a dropped frame is visible as a
*jump* instead of an ambiguous bit pattern, and why the measurement does not depend on compression
quality: the decoder only has to decide black or white at 40 sampled cells.

`tools/frame_ids.py` decodes every frame with FFmpeg, reads the cells with a 3×3 majority vote,
rejects frames where a cell is neither black nor white, and reports:

- `decoded_fps` — pictures in the container per second of PTS;
- `repeated_ids` — consecutive decoded pictures carrying the same counter;
- `forward_id_changes` / `skipped_id_values` / `reversed_ids` — how the counter moved;
- `observed_source_id_fps_lower_bound` — forward counter advances per second (**the number that
  matters**);
- `pts_interval_ms` — median, p95 and max spacing;
- `passes_capture_gate` — the strict verdict described below.

The clip is analysed as it was recorded. It is never retimed, never re-encoded and never
interpolated: any of those would manufacture the result it is supposed to measure.

## The gate

`passes_capture_gate` is true only when **all** of the following hold:

- at least 10 s of clip;
- no unreadable frame and no counter reversal anywhere (a single bad read makes the run
  inconclusive, not passing);
- distinct images per second within ±1 % of the requested rate;
- at most 1 % repeated counters;
- p95 spacing ≤ 1.25 and max spacing ≤ 2.5 intervals, i.e. no stutter hidden in the averages.

The thresholds live in `tools/frame_ids.py::measure` and are covered by
`tests/python/test_frame_ids.py`, including a synthetic 60 Hz source encoded at 120 fps that must
**fail** with exactly 660 repeated counters out of 1321 — the failure mode this whole file exists
to catch.

## Running it

```bash
./scripts/benchmark-frames.sh --arm matrix --seconds 20
```

The script serves `benchmark/pattern.html` to the device over `adb reverse` (no LAN, no firewall),
opens it in the device browser, asks you once to go fullscreen, and then measures five arms back to
back, changing exactly one variable per arm:

| `--arm` | Display name | Flags | Requested refresh | Purpose |
|---|---|---|---|---|
| `full` | `EncodeVirtualTest` | 2064 | none (AOSP default 60) | the bypass as it shipped before this audit |
| `refresh` | `EncodeVirtualTest` | 2064 | 120 | adds the one lever AOSP documents for virtual displays |
| `noname` | `KeepHzAblation` | 2064 | none | is the whitelisted name load-bearing? |
| `nogroup` | `EncodeVirtualTest` | 16 | none | is the display-group flag load-bearing? |
| `none` | `KeepHzAblation` | 16 | none | control: an ordinary capture |

Every arm writes `results/frames/<stamp>-<arm>/` with `clip.mkv`, `panel_before.txt`,
`panel_after.txt`, `engine.log`, `frame_ids.json` and `evidence.json`, plus a copy of
`evidence.json` one level up. Summarise a set with:

```bash
./tools/evidence_table.py results/frames/*.json
```

### Requirements and hygiene

- USB debugging on, device unlocked, no other recorder running (stock recorder, scrcpy, a
  MediaProjection app would each change the firmware's decision).
- Same start temperature for every arm, charger behaviour unchanged, brightness unchanged.
- The page must stay fullscreen and untouched: a notification or an incoming call invalidates the
  arm, and the analyser will report it rather than hide it.
- 20 s per arm is the supported default; 10 s is the minimum the gate accepts.

## Publishing results

A result is publishable when `evidence.json` exists for every arm of the matrix, the control arm
(`none`) and at least one bypass arm were measured in the same session, and the numbers are reported
as they are. A matrix where every arm fails is a useful result too, as long as it is stated
plainly.

## Relation to existing work (December 2026)

Knowing what already exists changes which claim is worth making.

- **scrcpy PR [#7013](https://github.com/Genymobile/scrcpy/pull/7013)** (September 2026, closed
  unmerged) asks a mirrored virtual display for the source refresh rate through
  `VirtualDisplayConfig.setRequestedRefreshRate`, and reports a 116-frame peak on a HONOR AAK-AN00
  with Android 16. That is the same lever as `--arm refresh` in this repository, reached from a
  different codebase. It is a strong precedent and it means the refresh request is not a novelty of
  KeepHz: the ablation exists precisely so the two levers (requested refresh vs. whitelisted
  display name) can be told apart instead of being bundled into one claim.
- **scrcpy issue [#4272](https://github.com/Genymobile/scrcpy/issues/4272)** (2023, still open) is
  the public report of the HUAWEI/HONOR 120 → 60 Hz drop during capture. No upstream fix exists.
- **AOSP** explains the 60 Hz baseline: `VirtualDisplayAdapter` returns the requested refresh or
  `60.0f`. It also says the synchronized-refresh vote belongs to `TYPE_EXTERNAL` displays and is off
  by default, so the panel lock seen on MagicOS is vendor policy, not stock behaviour.
- **No public, verified, root-free bypass specific to the MagicPad 2 was found.** Everything that
  claims 120 Hz on HONOR without a locked panel goes through root (disabling `hwaps`/`hnaps`/
  `iaware`) or through an unmerged patch on another model. The token `EncodeVirtualTest` appears in
  no public source: not in AOSP, not in code search, not in any forum.

The honest positioning that follows from this: the architecture (shell `app_process` + virtual
display + MediaCodec + audio loopback + TCP) is shared with scrcpy and its forks; the contribution
here is the HONOR-specific finding, the separated measurement, and a harness anyone can rerun. A
repository that claimed "first 120 FPS capture without root" would be wrong twice: on the precedent,
and on the missing distinct-frame evidence.
