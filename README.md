<img src="docs/images/hero.svg" alt="KeepHz: record an HONOR screen without losing 120 Hz. When you press record, the built-in recorder and scrcpy drop the panel to 60 Hz. KeepHz stays at 120." width="100%">

Start recording on an HONOR phone or tablet and MagicOS drops the screen from 120 Hz to 60, so the game you are recording slows down too. KeepHz is an Android app that records without that drop. No root, no PC, no cable.

[**Download for Android**](../../releases/latest) · [中文说明](README.zh-CN.md) · [How it works](docs/HOW_IT_WORKS.md)

<img src="docs/images/app.png" alt="The KeepHz app, ready and while recording: a large 120 Hz reading, one tick for every reading, and one button." width="100%">

*The app with demo data.*

## Record your first clip

1. Download `KeepHz-Android.apk` from [Releases](../../releases/latest) and open it.
2. Press **Record** and allow screen and audio.
3. Play. The video is in `Movies/KeepHz`.

## What you get

- **The game stays at its own speed.** You choose what goes in the file: 30 to 120 FPS, 720p to native, bitrate, H.265 or H.264, sound from everything, one app or nothing.
- **You see the real refresh rate.** The big number is the panel, read while you record. Every drop leaves a mark.
- **"Recording" means recording.** It shows only while new frames reach the file. If they stop, the phone vibrates and tells you.

## Tested devices

| Device | While recording with KeepHz | Same capture without the trick | Tested |
|---|---|---|---|
| **HONOR MagicPad 2**, MagicOS 10 | **120 Hz**, 120 different images per second | 60 | by me, Dec 2026 |
| **HONOR 200 Pro**, MagicOS 11 | **120 Hz**, 120 different images per second | 60 | by me, Dec 2026 |
| **HONOR 200**, MagicOS 11 | **120 Hz**, 117 different images per second | 60 | by me, Dec 2026 |
| **HONOR 400 Smart**, MagicOS 9 | **90 Hz**, 89 different images per second | 60 | by me, Dec 2026 |
| **HONOR MagicPad 4**, MagicOS 11 | **120 FPS** at native resolution | — | community, Dec 2026 |

My results come from the [PC version](docs/PC.md), counting numbered frames: [method and data](results/devices/2026-12-25_frame-id.md). Community results are reported by users with the Android app. I don't retest every device on every release.

The Android app uses the same trick. On the HONOR 200 Pro, recording at 120 FPS and native resolution for about a minute, the panel stayed at 120 Hz and the video missed 2 frames out of 6,437. On MagicOS 9 the PC version needs a permission that a normal app does not have, so the app may still drop to 60 there.

It relies on MagicOS, so it does nothing on other brands. Got another HONOR? Record for a minute and [tell me what happened](../../issues/new/choose). "It doesn't work" helps as much as "it works".

## Why it works

MagicOS slows the panel when it sees a screen capture, but skips a capture with one particular name. KeepHz uses that name. [The full explanation](docs/HOW_IT_WORKS.md) shows how to check it on your own firmware, and [the measurements](results/devices/2026-12-25_frame-id.md) compare the same capture with and without it.

## Good to know

- The same trick works on MagicOS 9, 10 and 11. A future HONOR update could still break it.
- Long recordings at 120 FPS can heat the device. 60 FPS is easier on it, and the game still runs at 120 Hz.
- You can have the video split into a new file every 5, 15 or 30 minutes. Recording goes on without a break.

## For PC and OBS

There is also a [PC version](docs/PC.md), over USB, for streaming with OBS and for watching game FPS and temperatures.

## Build it

`./android-recorder/build.sh` makes the app. Everything else is in [docs/BUILD.md](docs/BUILD.md).
