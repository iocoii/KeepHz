# Third-party notices

This repository contains **no third-party binaries**. Everything needed to build
or run it is either written here (MIT, see `LICENSE`) or fetched by you from its
own distributor.

| Project | License | How it is used |
|---|---|---|
| [scrcpy](https://github.com/Genymobile/scrcpy) | GPL-2.0 | Not redistributed. The PC version captures sound with the same method. No scrcpy code is in this repository. |
| Android SDK platform-tools (`adb`) | Apache-2.0 | External requirement, installed by you. |
| Android SDK `android.jar` + `d8` | Android SDK license | Build-time only, never committed. |
| FFmpeg / ffplay | GPL-3.0 (BtbN Linux build; Gyan Windows build) | Downloaded at first launch into `runtime/ffmpeg`, not redistributed; used for preview, recording, the browser screen view and probes. |
| OBS Studio | GPL-2.0 | External consumer of the MPEG-TS output. |

## Trademarks

HONOR, MagicOS, Qualcomm, Snapdragon and OBS Studio are trademarks
of their respective owners. This is an independent interoperability project; it
is not affiliated with, endorsed by, or supported by any of them.
