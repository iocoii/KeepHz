# Test a device and add it to the list

The test answers one question with numbers: **while KeepHz captures, how many different images per
second reach the PC, and does the panel stay at its high refresh?** No game is needed: the device
draws a frame counter and the PC reads it back from the video. How the counter works and what the
gate requires is in [EVIDENCE.md](EVIDENCE.md).

## You need

- Linux with `adb`, `ffmpeg`, `ffprobe`, Python 3.10+, and this repository (engine built with
  `./scripts/build.sh`)
- the device with USB debugging on, unlocked, with no other recorder or scrcpy running
- display refresh rate set to the highest fixed option (on MagicOS: *Display › Screen refresh rate ›
  High*, not *Dynamic*). Write down what you changed, and set it back afterwards

## Steps

1. Check the firmware (read-only):

   ```bash
   ./scripts/keephz.sh doctor
   ```

2. Install the frame-counter app. Browsers can be held below the panel rate by the vendor (Chrome
   stayed at 60 Hz on a HONOR 200 even with *High* selected), so use the native source:

   ```bash
   ./benchmark/pattern-app/build.sh --install
   ```

3. Run the five arms (about three minutes):

   ```bash
   TRANSPORT=usb KEEPHZ_PATTERN_APP=it.keephz.pattern/.Main \
     ./scripts/benchmark-frames.sh --arm matrix --fps 120 --seconds 15
   ```

4. Remove the app with `adb uninstall it.keephz.pattern`.

Several devices at once: give each its own serial and host ports, and start them a few seconds apart
(result folders are named by start time).

```bash
ANDROID_SERIAL=<serial> PORT=12355 OBS_PORT=12357 ... ./scripts/benchmark-frames.sh --arm matrix
```

## Read the result

| Arm | Expected when the bypass works |
|---|---|
| `full`, `refresh`, `nogroup` | panel at the high rate, distinct images close to the requested rate |
| `noname`, `none` | panel at 60 Hz, about 60 distinct images: these are the controls |

A run counts as **confirmed** when the controls drop to 60, the `full` arm keeps the panel up, and
`passes_capture_gate` is true. A run where the panel stays up but the gate fails is **partial**:
report the distinct-image figure. If the controls do not drop to 60, the device has no capture lock
to bypass; report that too.

If the panel is already below the target before you start the engine, the test is **invalid**, not
failed: fix the display setting first.

## Send it in

Open a device report with the `doctor` file from `results/devices/`, the `evidence.json` of the five
arms from `results/frames/`, the model, chip, MagicOS version and build, and the refresh setting you
used. Do not attach serial numbers or video clips.

## Does it work from a plain app, without adb?

`benchmark/probe-app` records through the normal Android consent dialog and only chooses the name of
its virtual display. Install it together with the pattern app, then run it twice, accepting the
dialog each time (force-stop both apps in between):

```bash
./benchmark/probe-app/build.sh --install
adb shell am start -n it.keephz.probe/.Main --es name EncodeVirtualTest
adb logcat -s KeepHzProbe                      # frames per second delivered to the app
adb shell dumpsys SurfaceFlinger | grep -m1 activeFrameRateMode
# then: --es name KeepHzControl   (the control; expected 60)
```

The probe counts delivered frames, not distinct ones.
