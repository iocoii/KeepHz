# Third-party notices

This repository contains **no third-party binaries**. Everything needed to build
or run it is either written here (MIT, see `LICENSE`) or fetched by you from its
own distributor.

| Project | License | How it is used |
|---|---|---|
| [scrcpy](https://github.com/Genymobile/scrcpy) | GPL-2.0 | Not redistributed. `scripts/patch_scrcpy.py` edits a `scrcpy-server` that **you** supply yourself, for the 120 Hz experiments; no scrcpy code ships in this repository. |
| Android SDK platform-tools (`adb`) | Apache-2.0 | External requirement, installed by you. |
| Android SDK `android.jar` + `d8` | Android SDK license | Build-time only, never committed. |
| FFmpeg / ffplay | GPL-3.0 (BtbN Linux build; Gyan Windows build) | Downloaded at first launch into `runtime/ffmpeg`, not redistributed; used for preview, recording, the browser screen view and probes. |
| OBS Studio | GPL-2.0 | External consumer of the MPEG-TS output. |
| VLC, TikTok LIVE Studio | own licenses | External, referenced in the Windows notes. |

## Device dumps and captured evidence

Device `dumpsys` output from the investigation and two short MPEG-TS captures used
as evidence for a reversed bug are kept only on the author's machine. They contain
device identifiers, installed-app names and display timings, so they are not part
of this repository, its release archives or its public snapshot.

## Game content

No game assets, footage or extracted HUD templates are included in this
repository. The unrelated highlight pipeline that used such material lives in a
separate project.

## Trademarks

HONOR, MagicOS, Qualcomm, Snapdragon, Call of Duty and OBS Studio are trademarks
of their respective owners. This is an independent interoperability project; it
is not affiliated with, endorsed by, or supported by any of them.
