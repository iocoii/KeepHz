# Roadmap

This file lists directions the project is exploring. **Nothing in the "Planned / Exploring" section is
implemented**, and no dates are promised. Current, measured behaviour and known limits are documented in
[`README.md`](README.md) and [`docs/EVIDENCE.md`](docs/EVIDENCE.md).

## Planned / Exploring (not yet implemented)

- **Adaptive Token Hunter** — doctor scanning around `g_unControlVdList` / `virtual_display_whitelist`
  in `libagp.so` to find firmware-specific display-name exemptions instead of assuming the current token.
- **Host-side Instant Replay Buffer** — ShadowPlay-style 30–60 s RAM ring buffer kept on the PC, saved on
  demand without touching the device capture path.
- **Thermal Autopilot** — step capture down (60→30 FPS) before Thermal Status 2 is reached.
- **Crowdsourced Compatibility Atlas** — a prefilled GitHub issue carrying an anonymised doctor JSON, plus
  an automatically generated table via Actions.
- **Dashboard v2** — inline preview, 1-click OBS through `obs-websocket` or scene export, a live
  `AUDIO_GAIN_DB` slider with VU-meter, and a Copy Support Bundle button.
- **Standalone / Shizuku research** — explore whether the capture path can run without a USB shell
  lifecycle; current evidence says MagicOS kills shell processes when USB is unplugged.
- **Clean-room Wireless Relay** — rework the relay for the late-join / multi-consumer bug; the current
  relay is known to be buggy for several consumers (OBS gets audio but no video).

## Android app (the main direction since 26 December 2026)

Built and working on a HONOR MagicPad 2 ([`android-recorder/`](android-recorder/README.md)). Next:

1. A long real match, then with the cable out, watching heat and the recording indicator.
2. Count distinct images in the app's own files.
3. A signed APK in Releases.
4. Other devices, when someone has them at hand. MagicOS 9 also needed `OWN_DISPLAY_GROUP`, which a plain
   app cannot request, so it may not work there.

## Not on the roadmap

Claims of distinct 120 FPS capture, new device compatibility or long-session thermal results are only
added when a measurement backs them; they are not roadmap items.
