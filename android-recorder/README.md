# KeepHz recorder (Android, no adb)

Records screen and game audio to `Movies/KeepHz` in MP4 files (split every 5 minutes by default), keeping the panel at its high
rate (see `results/devices/2026-12-25_frame-id.md`). Build: `./android-recorder/build.sh [--install]`.
The UI in `assets/` is the web dashboard (style and charts copied as they are) minus the PC-only parts.
Opened in a desktop browser it shows demo data (`#ok`, `#stalled`). Checked by hand on a HONOR MagicPad 2 (26 December 2026): it records and the panel stays at 120 Hz.
Not measured: long sessions, unplugged use, distinct images in its files, other devices.
