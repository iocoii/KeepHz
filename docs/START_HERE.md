# Start here: KeepHz

KeepHz sends an HONOR device's screen and game audio to your PC while trying to keep the device's display at 120 Hz. The dashboard opens in your browser; you do not need to compile anything when using a release.

[Italiano](START_HERE.it.md)

## What you need

- An HONOR phone or tablet with MagicOS, a USB **data** cable and a Windows 10/11 or Linux PC.
- An Internet connection for the first launch. Keep the USB cable connected throughout capture.
- OBS Studio if you want to stream or record through OBS (install it separately).
- On Linux, Python 3.10 or newer. The first launch downloads FFmpeg when it is missing, for preview, recording and the browser tablet screen view; OBS can receive the stream without it.

**Compatibility:** the HONOR MagicPad 2 (ROD2-W09, SM8635, MagicOS 10) is the only device with a complete benchmark. The HONOR 200 Pro (ELP-NX9, SM8635, MagicOS 11.0.0) has "Quick smoke test confirmed (10s capture + 120 Hz panel on MagicOS 11.0.0); full soak & frame-ID benchmark pending". No other device has a completed result; chips other than SM8635 are untested and more uncertain. **Run doctor** in the dashboard checks the prerequisites in about a minute; passing these checks does not guarantee successful capture or 120 Hz operation. Firmware updates can change compatibility.

## 1. Allow USB debugging on your HONOR

1. Open **Settings > About device** and tap **Build number** seven times. Enter your device unlock code if asked.
2. Open **Settings > System & updates > Developer options** and enable **USB debugging**.
3. Also enable **Allow ADB debugging in charge only mode**, if shown. Names and menu locations may vary slightly with your MagicOS language and version.
4. Connect the device to the PC with the USB data cable. Unlock its screen and accept **Allow USB debugging?**. Select **Always allow from this computer** only on a PC you trust.

You can turn USB debugging off again when you no longer use KeepHz.

## 2. Download and open

1. Visit [GitHub Releases](../../../releases/latest). Download `KeepHz-<version>-windows.zip` for Windows or `KeepHz-<version>-linux.tar.gz` for Linux. Choose the release archive, not GitHub's “Source code” archive.
2. Extract **all** files into a folder you can write to, such as a folder under Documents. Do not launch from inside the compressed archive.
3. On Windows, double-click **KeepHz.cmd**. On Linux, double-click **Start-KeepHz.sh** and choose **Run in Terminal** if offered. If your file manager will not run it, open its Properties, allow execution as a program and try again. You can also open a terminal in the extracted folder and run `./Start-KeepHz.sh`.

The first launch downloads Android tools when needed. Windows also downloads official portable Python and FFmpeg. Downloads stay inside `runtime/` in the extracted folder, with no administrator installation. Keep the launcher window open. Later launches reuse the downloaded files.

Linux uses your system's Python. When FFmpeg is not installed, the first launch downloads it into `runtime/ffmpeg`, with no administrator permission needed. If you prefer your distribution's package, install FFmpeg with your Software app; KeepHz uses the system copy when it exists. If the launcher reports missing Python, install Python 3.10+ through your distribution's software manager.

Your browser should open **http://127.0.0.1:8120**. If it does not, open that address yourself. This is a local page on your own PC.

## 3. Check and start capture

1. Select **Run doctor** and read its results. If the device is missing, unlock it and accept its USB debugging prompt.
2. Choose a capture quality card: **Cool** (30 FPS · 4 Mbps), **Balanced** (60 FPS · 10 Mbps, recommended) or **Max** (120 FPS · 30 Mbps). Capture FPS is separate from the device panel's refresh rate: a 30 FPS capture can coexist with a 120 Hz panel. **Advanced** keeps the raw FPS, bitrate and audio gain fields.
3. Audio defaults to **All device audio**. Use **Single app (isolated audio)** only if you want one app's playback; pick the app currently open on the device, choose it from the recent/running app list, or type its package name.
4. Select **Start engine**. Use **Preview** for a player window on the PC, **Show tablet screen** to watch the tablet inside the browser, or connect OBS below. The dashboard shows the observed panel refresh rate, temperatures and the foreground app's frame rate from SurfaceFlinger; it does not measure frame identity.
5. The **Recordings folder** row shows where files are saved and has an **Open folder** button. Press **Record** after the engine is running to save `keephz_<date>_<time>_<fps>fps.mp4` there. While recording, a **REC** badge shows elapsed time and size; when it finishes the page shows `Last saved: <file>`. The status banner at the top always says whether KeepHz is idle, previewing, recording or reporting an error.

**Heat matters.** Long capture sessions can make the device throttle and drop its refresh rate. Keep it ventilated, use a lighter capture setting and take a break if temperatures climb. Sustained 120 Hz is not guaranteed. The project's successful 30-minute test used active cooling and a 30 FPS capture.

## Connect OBS

Start the KeepHz engine first. In OBS:

1. Under **Sources**, click **+ > Media Source** and create a source.
2. Uncheck **Local File**.
3. Set **Input** to `tcp://127.0.0.1:12347?listen=0`.
4. Set **Input Format** to `mpegts` and enable hardware decoding if available.
5. Confirm. This one source carries both video and game audio; no manual audio offset is normally needed.

## Finish safely

End any preview or recording with **Finish current task** (the button names the running task), then select **Stop engine** to restore the device's capture settings. In the launcher window, press **Ctrl+C** to stop the dashboard. Closing the browser alone does not stop capture.

## Common problems

| What you see | What to do |
|---|---|
| No device, or “unauthorized” | Unlock the device, check USB debugging and accept its authorization prompt. Try another USB data cable or port. Keep only one device connected for the first attempt. |
| Windows still sees no device | Check Windows Update for USB driver updates, or use the driver instructions from official HONOR support. KeepHz does not bundle a device driver. |
| Linux: “no permissions” | Your Linux account needs access to the USB device. On Debian/Ubuntu install `android-sdk-platform-tools-common` using your software manager or `sudo apt install android-sdk-platform-tools-common`, then unplug and reconnect the device. On other distributions install their Android udev rules package or follow their documented udev setup. A logout/login may be needed after group changes. Do not run the dashboard as root. |
| Download fails | Check your Internet connection and retry. An integrity error means the download must not be used; repair the runtime as below. |
| “No verified checksum” | The launcher could not verify a downloaded tool against the pinned manifest. Download a completed release and retry; if it repeats, repair the runtime as below. |
| “Engine missing” | Download and extract the release archive. GitHub's source archive has no compiled engine. Developers can build it with `scripts/build.sh`; see [BUILD.md](BUILD.md). |
| Preview or recording unavailable on Linux | Close the launcher, run `./Start-KeepHz.sh --repair`, and reopen it so FFmpeg is downloaded into `runtime/ffmpeg`. OBS reception does not require FFmpeg on the PC. |
| Browser does not open | Keep the launcher running and open http://127.0.0.1:8120 manually. If the address is already in use, close the other KeepHz launcher and retry. |
| Doctor reports missing prerequisites, or OBS stays black | Check the doctor's details first. Compatibility is device- and firmware-dependent. Confirm the engine is running and check the OBS address and input format above. |
| Display drops below 120 Hz | Check temperature, lower capture FPS/bitrate and let the device cool. The dashboard reports panel Hz; it cannot promise the game itself runs at 120 FPS. |

To repair downloaded tools, stop the engine and close the launcher, then open a terminal in the extracted folder and run `KeepHz.cmd --repair` (Windows) or `./Start-KeepHz.sh --repair` (Linux). You can also delete only the `runtime/` folder while KeepHz is closed, then double-click the launcher again. The next launch downloads the tools again.
