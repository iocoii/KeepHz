# KeepHz for PC and OBS

Most people want the [Android app](../README.md). Use this version to stream with OBS, or to see game FPS and chip temperatures while you play. It captures screen and game audio over USB. The device must stay plugged in, with USB debugging on.

## Try it

1. Download the Windows or Linux archive from [Releases](../../../releases/latest) and extract it.
2. On the device, turn on USB debugging. Plug it in and accept the prompt.
3. Open `KeepHz.cmd` on Windows or `Start-KeepHz.sh` on Linux, then press **Start engine**.

The first launch downloads adb and, if needed, FFmpeg into the same folder. Linux needs Python 3.10 or newer.

For OBS, add a **Media Source**, untick *Local file*, and set the input to `tcp://127.0.0.1:12347?listen=0` with format `mpegts`. Picture and sound arrive together, already in sync.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/dashboard-dark.png">
  <img src="images/dashboard-light.png" alt="The KeepHz dashboard: a large 120 Hz reading, a strip with one tick per reading where three drops show in orange, frame rate, temperatures and capture controls." width="100%">
</picture>

The dashboard, replaying part of the 30-minute test below. Every tick is a reading: white is 120 Hz, orange is a drop.

## Does it hold 120 Hz?

With cooling, yes. Without it, about four minutes.

<img src="images/panel.svg" alt="Panel refresh during two recordings of the same game. On USB with a fan: 120 Hz for 96% of 30 minutes, with three 5-second drops and one of about a minute. On Wi-Fi without a fan: 120 Hz for about four minutes, then 90 Hz." width="100%">

Same game, same tablet, both recording at 30 FPS. Drawn from the raw logs: [first run](../results/benchmark-20260831_213124.csv), [second run](../results/benchmark-20260831_200607.csv).

Long recordings at 120 FPS overheat the tablet: use the 30 or 60 FPS preset and a fan.

## Build it

You need Linux, JDK 21 and the Android SDK with `platforms;android-35` and `build-tools;35.0.0`.

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
./scripts/build.sh              # tools/keephz.jar, reproducible
./scripts/keephz.sh doctor      # read-only check of the connected device
./scripts/keephz.sh start 60
./scripts/keephz.sh view 60
./scripts/keephz.sh stop        # puts the refresh-rate settings back
```

