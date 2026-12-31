# Test a device and add it to the list

The test records a frame counter drawn by the device and checks that the screen stays at its high
refresh rate and that no images are lost. No game is needed. [How it works](EVIDENCE.md).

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
| `noname`, `none` | panel at 60 Hz, about 60 distinct images |

If the screen is below its high rate before you start, fix the display setting and run it again. If
`noname` and `none` stay high too, your device does not slow down while recording and does not need KeepHz.

## Send it in

Open a device report with the `doctor` file from `results/devices/`, the `.json` files of the five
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
# then: --es name KeepHzControl   (expected 60)
```
