# How the frame test works

A video can say 120 FPS and contain every image twice. To count the real ones, the device draws a
number that changes at every frame, and the PC reads it back from the recorded video.

`benchmark/pattern.html` and the app in `benchmark/pattern-app` draw the counter as black and white
cells. `tools/frame_ids.py` reads them from the original file, with no re-encoding, and reports:

- `observed_source_id_fps_lower_bound`: different images per second, the number in the device table;
- `repeated_ids` and `skipped_id_values`: repeated and missing images;
- `pts_interval_ms`: spacing between images;
- `passes_capture_gate`: true when the clip is at least 10 s long, every frame is readable, the rate
  is within 1% of the requested one, at most 1% of images repeat and there are no visible stutters.

## Run it

```bash
./scripts/benchmark-frames.sh --arm matrix --seconds 20
```

It records five times, changing one thing at a time:

| `--arm` | Display name | Flags | Requested refresh | Purpose |
|---|---|---|---|---|
| `full` | `EncodeVirtualTest` | 2064 | none (AOSP default 60) | the trick alone |
| `refresh` | `EncodeVirtualTest` | 2064 | 120 | adds the one lever AOSP documents for virtual displays |
| `noname` | `KeepHzAblation` | 2064 | none | without the name |
| `nogroup` | `EncodeVirtualTest` | 16 | none | without the separate display group |
| `none` | `KeepHzAblation` | 16 | none | an ordinary capture |

Results go to `results/frames/`. To put them in a table:

```bash
./tools/evidence_table.py results/frames/*.json
```

Keep the device unlocked, the page fullscreen and other recorders closed. The steps for a new device
are in [DEVICE_TESTING.md](DEVICE_TESTING.md).

## Related work

- scrcpy issue [#4272](https://github.com/Genymobile/scrcpy/issues/4272) reports the drop from 120 to 60 Hz on HUAWEI and HONOR devices.
- scrcpy PR [#7013](https://github.com/Genymobile/scrcpy/pull/7013) asks the virtual display for the source refresh rate, the same idea as `--arm refresh` here.
