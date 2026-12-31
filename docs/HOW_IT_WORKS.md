# How it works

When a screen capture starts, MagicOS drops the panel to 60 Hz. The check looks at the **name** of the virtual display used for the capture. One name, `EncodeVirtualTest`, is let through. KeepHz gives its display that name, so the panel stays at 120 Hz.

The name is in a system library, `libagp.so`, next to a list called `virtual_display_whitelist` and the message `the virtualDisplay don't need to control`.

## Check it on your device

```bash
adb shell 'find /system/lib64 /vendor/lib64 /system_ext/lib64 /product/lib64 -name libagp.so' \
  | tr -d '\r' | head -1 | xargs -I{} adb pull {} /tmp/libagp.so
strings /tmp/libagp.so | grep -E 'EncodeVirtualTest|virtual_display_whitelist'
```

If it prints the name, the trick should work. `./scripts/keephz.sh doctor` does the same check for you.

## The name makes the difference

The same capture, changing one thing at a time, on four devices:

| Capture | Panel |
|---|---|
| with the name | stays at 120 Hz (90 on the HONOR 400 Smart) |
| with any other name | 60 Hz |
| with the name, without the separate display group | stays high on MagicOS 10 and 11, drops to 60 on MagicOS 9 |

[Results](../results/devices/2026-12-25_frame-id.md) · [How they were measured](EVIDENCE.md)

## A smooth video too

Android gives a capture 60 images per second unless you ask for more, even with the screen at 120 Hz. The PC version asks for 120, so the video is as smooth as the screen.

## Sound

The Android app uses the normal Android playback capture. The PC version uses the same method as scrcpy. Both record what the device plays. The microphone is used only by the app, and only if you turn on "Add my voice".
