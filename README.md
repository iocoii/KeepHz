<img src="docs/images/hero.svg" alt="KeepHz: record an HONOR screen without losing 120 Hz. When you press record, scrcpy and the built-in recorder drop the panel to 60 Hz. KeepHz stays at 120." width="100%">

Start recording an HONOR tablet and MagicOS drops the screen from 120 Hz to 60, so the game you are recording slows down too. scrcpy triggers the same drop. KeepHz captures screen and game audio without it, sends them to your PC over USB, and works with OBS. It runs from adb, without root. While it is on it raises the device's refresh-rate settings, and puts them back when you stop it.

**New: KeepHz for Android.** An app that records on the device itself: no PC, no cable, no adb, no root. [Jump to it](#android-app).

[**Download**](../../releases/latest) · [Beginner's guide](docs/START_HERE.md) · [Guida in italiano](docs/START_HERE.it.md) · [How it works](docs/HOW_IT_WORKS.md)

## Android app

<img src="docs/images/android-app.png" alt="The KeepHz Android app on a HONOR MagicPad 2: a large 120 Hz reading and a Record button." width="100%">

Press **Record**, allow screen and audio, play. The video lands in `Movies/KeepHz`.

- **You choose the video**: 30 to 120 FPS, 720p to native, bitrate, H.265 or H.264, all audio, one app or none. These change the file, not your game.
- **It tells the truth about recording**: "Recording" shows only while the file is growing with new frames. If it stops, the phone vibrates and notifies you.
- **Why the panel stays at 120 Hz**: the app gives its capture the one display name MagicOS does not slow down ([evidence](results/devices/2026-12-25_frame-id.md)).

Tested by hand on a HONOR MagicPad 2 with short recordings. A plain app using the same method held 120 Hz on a HONOR 200 Pro. Long sessions, other devices and the number of different images in the app's files are not measured yet. There is no APK download yet: build it with `./android-recorder/build.sh --install`.

The PC version below adds OBS, game FPS and chip temperatures.

## Does it work on my device?

| Device | Status |
|---|---|
| **HONOR MagicPad 2**, MagicOS 10 | Works. 30-minute test below, 120 distinct images per second |
| **HONOR 200 Pro**, MagicOS 11 | Works: 120 distinct images per second in a short test. Long session not tried yet |
| **HONOR 200**, MagicOS 11 | Partial: 117 per second with an older frame limiter |
| **HONOR 400 Smart**, MagicOS 9 | Partial: the panel stayed at 90 Hz although set to High |
| Other HONOR with Snapdragon 8s Gen 3 | Likely, nobody has tried |
| HONOR with another chip | Unknown |
| Other brands | No, it relies on MagicOS |

`Run doctor` in the dashboard checks your firmware in about a minute and changes nothing. If your device is not in the table, [send the report](../../issues/new/choose): a "doesn't work" is as useful as a "works".

Short frame-ID tests: [results](results/devices/2026-12-25_frame-id.md) · [add your device](docs/DEVICE_TESTING.md).

## Try it

1. Download the Windows or Linux archive from [Releases](../../releases/latest) and extract it.
2. On the device, turn on USB debugging. Plug it in and accept the prompt.
3. Open `KeepHz.cmd` on Windows or `Start-KeepHz.sh` on Linux, then press **Start engine**.

The first launch downloads adb and, if needed, FFmpeg into the same folder. Linux needs Python 3.10 or newer.

For OBS, add a **Media Source**, untick *Local file*, and set the input to `tcp://127.0.0.1:12347?listen=0` with format `mpegts`. Picture and sound arrive together, already in sync.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img src="docs/images/dashboard-light.png" alt="The KeepHz dashboard: a large 120 Hz reading, a strip with one tick per reading where three drops show in orange, frame rate, temperatures and capture controls." width="100%">
</picture>

The dashboard, replaying part of the 30-minute test below. Every tick is a reading: white is 120 Hz, orange is a drop.

## Does it hold 120 Hz?

With cooling, yes. Without it, about four minutes.

<img src="docs/images/panel.svg" alt="Panel refresh during two recordings of the same game. On USB with a fan: 120 Hz for 96% of 30 minutes, with three 5-second drops and one of about a minute. On Wi-Fi without a fan: 120 Hz for about four minutes, then 90 Hz." width="100%">

Same game, same tablet, both recording at 30 FPS. Drawn from the raw logs: [first run](results/benchmark-20260831_213124.csv), [second run](results/benchmark-20260831_200607.csv).

## What it does not do yet

- **Different images per second** were counted only on short clips from the PC engine ([results](results/devices/2026-12-25_frame-id.md)), not on long sessions, real games or the Android app.
- **Long recordings at 120 FPS overheat the tablet.** Use the 30 or 60 FPS preset and a fan.
- **With the PC version, the USB cable has to stay in.** MagicOS stops the engine when it is unplugged, even if the video travels over Wi-Fi.
- **An HONOR update can break it.** KeepHz uses an exception inside MagicOS that HONOR can remove. `doctor` tells you if yours still has it.

## Build it yourself

You need Linux, JDK 21 and the Android SDK with `platforms;android-35` and `build-tools;35.0.0`.

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
./scripts/build.sh              # tools/keephz.jar, reproducible
./scripts/keephz.sh doctor      # read-only check of the connected device
./scripts/keephz.sh start 60
./scripts/keephz.sh view 60
./scripts/keephz.sh stop        # puts the refresh-rate settings back
```

## Go deeper

- [How it works](docs/HOW_IT_WORKS.md): the three levers, and how to check the claim on your own firmware
- [Dashboard](docs/UI.md) · [Wireless recording](docs/WIRELESS_RECORDING.md) · [Reproducible build](docs/BUILD.md)
- [Every test so far](results/test-matrix.md), including the ones that failed
- [Research notes](docs/research/README.md), in Italian
- [Roadmap](ROADMAP.md)

## Legal

[MIT](LICENSE). No third-party binaries ([notices](THIRD_PARTY_NOTICES.md)). Not affiliated with HONOR or Activision. KeepHz uses permissions that adb already grants and does not modify the game. Use it on your own device, at your own risk.
