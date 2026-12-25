# Evidence-backed bypass candidates

Research date: 2026-10-24. Scope: HONOR MagicPad 2, shell UID 2000, no root. **No device was connected; none of the new experiments below was executed.** Only this document was written. Public-source retrieval was attempted but DNS resolution failed; conclusions below use local evidence, not unverified Qualcomm key lists.

Candidates are ordered by expected value relative to implementation/test cost. “Confirmed by code” describes a branch or API, not successful device validation. Experiments are instructions for a later device session and may create temporary files then. Stop the normal recorder before running the capture probe; do not run competing encoders. Use a private test scene or training mode for initial tests.

## 1. Five additional display-name exemptions, including the short token `vd`

**Idea:** Keep flags `2064` and replace the display name with an independently verified member of AGP's second whitelist, providing fallback names for firmware portability.

**Evidence:** In `binaries/libagp.so`, static initialization at ELF virtual addresses `0x1a6e48..0x1a70d0` constructs five strings and initializes `AGP::HighFreqXmlConfig::g_unControlVdList` (object at `0x327ea8`, size 24). At `0x1a70c8`, `w2 = 5`; `0x1a70d0` calls the vector initializer. String addresses are also file offsets in this build's `.rodata`:

| Token | String offset | Initializer reference |
| --- | --- | --- |
| `flutter` | `0x9cb7f` | `0x1a6e48` |
| `PreloadDisplay` | `0x9a4b2` | `0x1a6ec0` |
| `test-vd` | `0xb1a9c` | `0x1a6f40` |
| `virtual_display_ls` | `0xb8544` | `0x1a6fc0` |
| `vd` | `0xa67bf` | `0x1a7040` |

`AGP::FrameRateManager::OnVirtualDisplayEventReceived` (`0x16dfd4`, size 1564) first searches for `EncodeVirtualTest`, then loads this vector at `0x16e054`. The vector loop uses a substring search (`memchr`/`memcmp` pattern at `0x16e120..0x16e18c`), not package identity or equality. A match reaches the log at `0x16e190`, string `0xa6866`: `the virtualDisplay don't need to control`, then exits via `0x16e4c8`. A miss reaches `0x16e1b8`, which **does** invoke the recording/status path. This corrects the branch description in `notes/investigation.md:46`, which labels `0x16e1b8` as the skip destination.

**Confidence:** **Confirmed by code** for the five defaults and substring exemption on this ELF. **Plausible** as fallback on other builds; the same names there must be checked separately. Nearby package strings such as `com.qq.reader` are not evidence of a display exemption.

**Experiment:** Build the appendix probe once, select a USB serial, and run each name while the same scene renders at 120 FPS:

```bash
export ANDROID_SERIAL='REPLACE_WITH_USB_SERIAL'
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture EncodeVirtualTest legacy 30 20 /data/local/tmp/bypass.hevc
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture keephz-vd legacy 30 20 /data/local/tmp/bypass.hevc
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture flutter legacy 30 20 /data/local/tmp/bypass.hevc
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture PreloadDisplay legacy 30 20 /data/local/tmp/bypass.hevc
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture virtual_display_ls legacy 30 20 /data/local/tmp/bypass.hevc
```

During each 20-second run, in another terminal:

```bash
adb shell dumpsys display
adb shell dumpsys SurfaceFlinger | rg 'activeFrameRateMode|displayManagerPolicy'
adb shell logcat -d -s AGPService | rg 'virtualDisplay|recording|targetFPS'
```

Success: encoded picture exists, physical panel remains at 120 Hz, and no global `PRIORITY_SYNCHRONIZED_*` clamp appears. Independently verify game frame production using the existing `benchmark-monitor.sh` methodology. Failure: empty capture, new 60 Hz votes or AGP's recording target becomes 60. A non-exempt name is an optional negative control, but it can leave the known cached 60 FPS state; refocus the game between tests (`notes/investigation.md`, §3).

**Risk:** Low stability risk; vendor exemptions are unsupported and can change. No privilege escalation is involved. Game recording/anti-cheat terms still apply; no evidence here establishes publisher approval of this naming bypass.

## 2. Prevent the charging-only branch from disabling ADB

**Idea:** Test HONOR's existing `allow_charging_adb` setting before switching USB to charging-only, rather than relying on process detachment to survive an ADB shutdown.

**Evidence:** Direct DEX inspection, `framework/services-magic.jar!classes.dex`:

- `HwUsbDeviceManager.isChargingOnly`, `code_item 0x593738`: reads global `allow_charging_adb` at relative byte offset `+0x4`; returns false when it equals 1, otherwise consults `mChargingOnlySelected`.
- `HwUsbDeviceManager.setAllowChargingAdbState`, `code_item 0x594d60`: calls `isChargingOnly` at `+0x0`; on its true branch writes global `adb_enabled = 0` (`+0x10..+0x16`), system `hdb_enabled = 0`, and calls `setEnabledFunctions(0, ...)`.
- `AllowChargingAdbSettingsObserver.onChange`, `code_item 0x59306c`: reads the same setting and sends message 104 (`+0x5e..+0x62`); `handleHnMessage`, `0x59457c`, invokes `setAllowChargingAdbState` at `+0x42`.

These are DEX code-item offsets within the uncompressed `classes.dex`, not offsets into the ZIP container. They are verified instruction-boundary references; the descriptions above are reconstructions, not Java decompiler quotations.

**Confidence:** **Confirmed by code** that this setting bypasses this particular charging-only condition. **Plausible** for retaining ADB during a USB function transition. It is **not** proof of surviving physical USB removal or a separate UID cleanup policy.

**Experiment:** Record and restore the setting exactly, including its absent state:

```bash
OLD_ALLOW=$(adb shell settings get global allow_charging_adb | tr -d '\r')
adb shell settings put global allow_charging_adb 1
adb shell settings get global allow_charging_adb
adb shell dumpsys adb
adb shell dumpsys usb
adb shell getprop init.svc.adbd
```

Select **charging only / no data transfer** on the tablet, then repeat those last three commands. If they remain available, run a 60-second capture with the appendix probe and finally repeat the physical-unplug matrix in candidate 3. Restore after reconnecting if necessary:

```bash
if [ "$OLD_ALLOW" = null ]; then
  adb shell settings delete global allow_charging_adb
else
  adb shell settings put global allow_charging_adb "$OLD_ALLOW"
fi
```

Success for this candidate: charging-only selection leaves `adb_enabled`, `adbd` and the capture alive for 60 seconds. Failure: setting rejected/reverted or transition still disables ADB. Report unplug survival separately.

**Risk:** Enables debugging while charging; restore the previous value and retain host authorization. A USB transition can interrupt capture and control access. No game-process change; normal recording terms remain relevant.

## 3. Separate transport-triggered `adbd` teardown from an actual shell-UID kill

**Idea:** Launch through paired Wireless Debugging **after** USB is already absent, and compare daemon/process identity across unplug; avoiding the teardown event may work even when detaching an earlier process fails.

**Evidence:** `framework/services.jar!classes.dex`, `AdbService.setAdbdEnabledForTransport`, `code_item 0x315bdc`, stores `mIsAdbUsbEnabled` or `mIsAdbWifiEnabled`, then branches on the requested enable boolean: `startAdbd()` at `+0x18`, **`stopAdbd()` at `+0x20`**. This method does not OR the two transport states before stopping. `framework/services.jar!classes3.dex`, `UsbDeviceManager$UsbHandlerHal.setUsbConfig`, `code_item 0x2ac11c`, calls `AdbManagerInternal.stopAdbdForTransport` at `+0xe2` on its non-ADB-function branch. This is a concrete daemon-lifecycle path, but it has not been proved to be the path taken on physical unplug.

`docs/WIRELESS_RECORDING.md:10` records shell processes dying even with wireless/Shizuku. Later device-session entries at 2026-08-30 01:50 and 18:13 supersede the early claim that TLS pairing alone solved cable-free operation. The local decompiled directories contain only selected display/framework classes, not the USB/iAware implementation; original DEX inspection was necessary. No `killShell` implementation or causal UID-2000 sweep was established by this research. The device's `init.rc`, `adbd` binary and unplug-time log are not present in the supplied corpus.

**Confidence:** **Confirmed by code** for the transport stop path; **plausible** that daemon teardown explains shared death of shell descendants. Post-unplug relaunch is an untested hypothesis. `setsid` changes session identity, not credentials or necessarily service-cgroup membership.

**Experiment:** Enable/pair native Wireless Debugging in Android settings. Replace the placeholders with the current pairing and TLS connection endpoints; these are different ports:

```bash
USB='REPLACE_WITH_USB_SERIAL'
TLS='REPLACE_WITH_IP_AND_TLS_CONNECT_PORT'
adb pair 'REPLACE_WITH_IP_AND_PAIRING_PORT'
adb connect "$TLS"
adb -s "$TLS" shell id
adb -s "$USB" shell 'pidof adbd; getprop init.svc.adbd; settings get global adb_enabled; settings get global adb_wifi_enabled'
adb -s "$USB" shell 'ps -A -o PID,PPID,PGID,SID,UID,ARGS' | rg 'adbd|app_process|shizuku'
adb -s "$TLS" logcat -b all -v monotonic > /tmp/keephz-unplug.log
```

Keep logcat in its own terminal; unplug physically. In another terminal:

```bash
adb -s "$TLS" shell 'id; pidof adbd; getprop init.svc.adbd; settings get global adb_enabled; settings get global adb_wifi_enabled'
adb -s "$TLS" shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture EncodeVirtualTest legacy 30 60 /data/local/tmp/bypass.hevc
```

If TLS is unreachable, reconnect USB and inspect `/tmp/keephz-unplug.log`, `adb shell logcat -b all -d`, `adb shell dumpsys adb`, and `adb shell dumpsys usb`. Where permitted, compare `/proc/PID/cgroup` for the capture before/after, replacing PID with its measured value. Do four separate trials: pre-unplug launch; post-unplug launch; charging-only transition with candidate 2; cold-boot native TLS with no USB connection during that boot.

Success: post-unplug/cold-boot shell capture produces frames for 60 seconds, and later a full gameplay session, without USB. Failure: TLS cannot execute commands, or a newly launched process also dies. Changed `adbd` PID supports daemon restart; unchanged daemon plus selective shell deaths points elsewhere. A lost connection alone does not identify who killed a process.

**Risk:** Interrupts recording; native paired TLS retains Android host authorization. Do not expose legacy TCP 5555 as a substitute. No permission or game-policy bypass beyond the existing capture path.

## 4. Query the real encoder, then remove unnecessary realtime hints

**Idea:** Enumerate Qualcomm vendor parameters and supported encoder complexity, then A/B a recording-oriented configuration with fewer realtime hints at the same resolution/FPS/bitrate.

**Evidence:** `src/com/honor/bypass/KeepHz.java:119..128` requests `capture-rate`, `operating-rate`, `priority=0`, `low-latency=1`, `latency=0` and `vendor.qti-ext-enc-low-latency.enable=1`. `logs/keephz.log:11` reports `c2.qti.hevc.encoder`. This proves configuration was attempted and the codec started, **not** that every key was consumed.

All six saved `dumpsys_media_codec.txt` device dumps (kept locally, not published) are only 32 bytes: `Can't find service: media.codec`. They cannot establish any Qualcomm capabilities. In `framework/framework.jar!classes2.dex`, `MediaCodec.getSupportedVendorParameters`, `code_item 0x4be004`, delegates to `native_getSupportedVendorParameters`; `getParameterDescriptor`, `0x4bd82c`, delegates to its native equivalent. The same DEX contains standard strings `video-qp-i-min/max`, `video-qp-p-min/max`, `video-qp-b-min/max`, `operating-rate` and `low-latency`. Their presence proves framework vocabulary, not HEVC support on this SoC.

**Confidence:** **Confirmed by code** for introspection APIs and current hints; **plausible** for power savings from a less aggressive profile. Lower complexity can trade compression quality for work; removing low-latency can also increase buffering or save nothing. No watts or temperature reduction is claimed.

**Experiment:** Use the appendix probe:

```bash
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe list
adb shell dumpsys -l | rg -i 'media|codec'
adb shell 'ls /vendor/etc/media_codecs*.xml /odm/etc/media_codecs*.xml 2>/dev/null'
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture EncodeVirtualTest legacy 30 60 /data/local/tmp/base.hevc
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture EncodeVirtualTest legacy 30 60 /data/local/tmp/recording.hevc -low-latency -latency -vendor.qti-ext-enc-low-latency.enable priority:i:1
```

Then isolate each changed key in separate trials, keeping `operating-rate=30` initially. Test `complexity:i:N` only with N inside the printed encoder complexity range. Test QP bounds only if codec capabilities/input/output diagnostics support them; a higher minimum QP may reduce quality/bitrate but is not a demonstrated thermal optimization. For intra-refresh, ROI and vendor QP/latency knobs, use **only names and types printed by `list`**; no guessed vendor aliases. A descriptor's type is not a supported-value range. Do not assume ROI is useful without a real spatial quality requirement.

Pull and inspect each raw stream:

```bash
adb pull /data/local/tmp/base.hevc /tmp/base.hevc
adb pull /data/local/tmp/recording.hevc /tmp/recording.hevc
ffprobe -v error -f hevc -count_frames -show_entries stream=codec_name,width,height,nb_read_frames -of default=nw=1 /tmp/recording.hevc
ffmpeg -v error -f hevc -i /tmp/recording.hevc -f null -
adb shell dumpsys thermalservice
adb shell top -b -n 1
```

Use repeated cold-start gameplay A/B runs of at least 20 minutes with the project's normal A/V benchmark before adopting a profile. Success: valid decode and comparable quality/pacing, panel/game remain near 120, with repeatably lower thermal slope or later sustained downshift. Failure: ignored settings, configure error, queue stalls, unacceptable latency/quality, or no reproducible improvement. Probe counts and raw elementary streams do not provide the final A/V timestamp or latency validation.

**Risk:** Codec errors/stalls and quality loss; experimental keys may be silently ignored. Keep normal thermal protection active. No game interaction; captured content and publisher terms remain unchanged.

## 5. Bypass the fragile relay with a host-side demux/remux fan-out

**Idea:** Use one direct tablet connection and FFmpeg stream-copy fan-out on the PC, avoiding custom TS packet splicing and additional tablet clients.

**Evidence:** `results/wireless-wip/README.md`, §§0–4, records direct HEVC/AAC success versus relay `stream,unknown`. This research reproduced those results read-only:

```text
ffprobe ... results/wireless-wip/good-direct-1.5mb.ts -> hevc,1920,1200 + aac
ffprobe ... results/wireless-wip/bad-relay-500k.ts   -> unknown + aac
```

The dossier identifies a PES mismatch before HEVC probe completion around packets 966–972. Current `tools/keephz_relay.py:248` already gates late clients on complete PES/IRAP, and current `KeepHz.java:130` uses periodic random-access pictures. Those are newer than the old fixture; the fixture's failure does **not** prove today's live relay still fails. `MpegTsMuxer` and relay code also contain parameter-set handling. This candidate is an independently testable alternative, not a claim that a duplicate config fix is still missing.

**Confidence:** **Plausible**. Direct upstream decoding is locally demonstrated; FFmpeg's new muxer can eliminate the relay's packet-phase dependency, but late-join recovery and continuity must still be measured.

**Experiment:** Start the existing capture in pull mode and replace TABLET_IP with the current address. In one terminal:

```bash
TABLET_IP='REPLACE_WITH_TABLET_IP'
ffmpeg -hide_banner -f mpegts -i "tcp://$TABLET_IP:12347" \
  -map 0:v:0 -map '0:a:0?' -c copy -t 60 -f tee \
  '[f=mpegts]udp://127.0.0.1:15000?pkt_size=1316|[f=mpegts]udp://127.0.0.1:15001?pkt_size=1316|[f=matroska]/tmp/keephz-fanout.mkv'
```

After 6 seconds, start clients in other terminals:

```bash
ffplay -f mpegts 'udp://127.0.0.1:15000?fifo_size=65536&overrun_nonfatal=1'
ffprobe -v error -f mpegts -read_intervals '%+8' -show_entries stream=codec_name,width,height -of csv 'udp://127.0.0.1:15001?fifo_size=65536&overrun_nonfatal=1'
ffmpeg -v error -i /tmp/keephz-fanout.mkv -f null -
```

The last command runs after the producer finishes. UDP destinations are distinct loopback ports, one per consumer. Repeat client joins at 1/6/20 seconds, including a moving scene and a static screen. Success: all clients identify HEVC/AAC and show a clean picture within the next actual random-access interval, without increasing tablet upstream-client count. Failure: unknown codec, persistent corruption, A/V drift or unbounded delay. If a static source emits no new picture, host remux alone cannot manufacture a fresh IDR. TCP direct N-client capture is also a useful control; it is already supported by the tablet broadcaster but can add link traffic and backpressure.

**Risk:** Host CPU/queueing, local UDP loss, dependency on FFmpeg build and late-join headers. Keep UDP on loopback; the tablet's existing raw LAN listener has no transport authentication. No game modification; apply normal recording terms.

## 6. USB networking as a direct media path, retaining USB lifecycle

**Idea:** Compare direct TCP over USB RNDIS/NCM against `adb forward`, removing the ADB media hop while keeping a physical cable for the known lifecycle requirement.

**Evidence:** `service_list.txt:339` in the 2026-08-27 device snapshot lists `tethering`. The same snapshot's `getprop.txt:1584` shows the baseline composite functions `hisuite,mtp,mass_storage,adb`; it does not show RNDIS/NCM active. In `services-magic.jar!classes.dex`, `UsbP2pCommands.isUsbRndisEnabled` (`code_item 0x1f6c90`) tests function bit `0x20`, and `setUsbFunction` (`0x1f6d34`) passes `0x20` to `UsbManager.setCurrentFunctions`. Its local `startTethering`, `isTetheringStarted` and `tetherInterface` methods are false-return stubs (`0x5af078` / `0x5af064`), so this HONOR P2P helper is **not** a demonstrated working shortcut.

**Confidence:** **Plausible** for the standard USB tethering path, confirmed only that RNDIS plumbing exists. NCM hardware/config support is unverified. Lower CPU/latency is a benchmark question; direct IP still uses TCP and USB gadget processing.

**Experiment:** Save current USB functions, enable **USB tethering** in Android's normal UI, then discover the assigned address. UI tethering is preferred to merely changing USB function bits because it also requests network addressing:

```bash
adb shell svc usb getFunctions
adb shell ip -o -4 addr show
ip -br address
adb shell dumpsys tethering
adb shell svc usb
```

If UI tethering is unavailable and `svc usb` help lists `setFunctions`, a separate diagnostic is `adb shell svc usb setFunctions rndis`; it can re-enumerate USB and does not itself prove DHCP/tethering has started. Reconnect and start the capture **after** switching functions. Do not assume an `ncm` option works unless this device advertises/supports it. Set USB_NET_IP to the tablet address on the new USB interface:

```bash
USB_NET_IP='REPLACE_WITH_TABLET_USB_NETWORK_IP'
ffprobe -v error -show_entries stream=codec_name,width,height -of csv "tcp://$USB_NET_IP:12347"
ffmpeg -v warning -i "tcp://$USB_NET_IP:12347" -t 60 -map 0:v:0 -map '0:a:0?' -c copy /tmp/keephz-usbnet.mkv
adb shell top -b -n 1
adb shell dumpsys thermalservice
```

Compare three equal-length runs per transport with the same scene/encoder and charging state. Success: stable direct USB-network video, ADB lifecycle preserved, measurable CPU/latency/energy benefit. Failure: no gadget/address/route, killed engine, worse latency or no material benefit. Disable tethering in the UI afterward; if function selection was changed explicitly, restore the exact saved `svc usb getFunctions` value through the supported `setFunctions` interface.

**Risk:** USB re-enumeration interrupts ADB/capture; tethering may change the PC's default Internet route or expose a listener to the attached host. Restrict media to the USB link. No game hook; recording terms still apply.

## 7. Keep the legacy mirror clock; reduce encoder input rate at the proven boundary

**Idea:** Treat mirror refresh and encoding FPS as separate controls, preserving the working mirror while testing a smaller capture profile instead of retrying a 30 Hz virtual mode.

**Evidence:** `KeepHz.java:147` sets float `max-fps-to-encoder`; its comment at `:176` explicitly retains the legacy mirror after requested 30 Hz produced no frames. A local device A/B on 2026-08-31 21:05 (Surface hint, rollback, a valid 30.004 FPS HEVC/AAC smoke capture) is recorded in the private device notes, not in this repository. `results/BENCHMARK_20260831_213124.md` records a 30-minute 1280×800@30/4 Mbps recording, 86.9% panel time at 120 Hz, and no persistent 90 Hz. It also records thermal status up to 3; this is not a universal “thermal status <2” pass.

**Confidence:** **Confirmed by local recorded tests** for the legacy mirror + pre-encoder 30 FPS path. **Plausible** incremental gain from 1152×720@30/3 Mbps. The precise reason the requested-refresh path starves remains unknown: a created display/mode is not evidence that mirrored buffers reach its Surface. `DisplayManagerService.createVirtualDisplayInternal` is not successfully decompiled locally (`decompiled/services/.../DisplayManagerService.java:1700`), and SurfaceFlinger/HWC implementation evidence is missing.

**Experiment:** First distinguish Surface/mirror starvation from encoder throttling using the appendix probe (moving scene, same 2064 flags/name). Requested rate `0` exercises the config-builder path without a 30 Hz request; `legacy` uses the old overload:

```bash
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture EncodeVirtualTest legacy 30 15 /data/local/tmp/legacy.hevc
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture EncodeVirtualTest 0 30 15 /data/local/tmp/config0.hevc
adb shell env CLASSPATH=/data/local/tmp/bypass-probe.jar app_process / BypassProbe capture EncodeVirtualTest 30 30 15 /data/local/tmp/config30.hevc
```

Read `dumpsys display` / SurfaceFlinger during each run, and the probe's `frames=` counter. Legacy and builder-0 working but builder-30 yielding only codec config isolates requested refresh more strongly; both builder variants failing implicates a different builder/default path. This is a diagnostic, not a proposed repeated attempt to deploy the already failed 30 Hz mode.

For the useful optimization, run the existing A/V benchmark after cooling to the same start temperature:

```bash
CAPTURE_WIDTH=1280 CAPTURE_HEIGHT=800 CAPTURE_FPS=30 BITRATE=4000000 MEDIA_TRANSPORT=usb DURATION=1800 ./scripts/benchmark-tablet.sh
CAPTURE_WIDTH=1152 CAPTURE_HEIGHT=720 CAPTURE_FPS=30 BITRATE=3000000 MEDIA_TRANSPORT=usb DURATION=1800 ./scripts/benchmark-tablet.sh
```

Success: comparable game frame pacing, valid HEVC/AAC and monotonic PTS, improved repeated thermal results; 1152×720 has 19% fewer encoder pixels than 1280×800. Failure: quality loss outweighs benefit or throttling remains unchanged. This boundary reduces encoder work, not necessarily SurfaceFlinger/HWC composition work. An ImageReader that discards frames still incurs upstream composition and can add copies; toggling `setSurface(null)` may stop/reactivate the display and provoke policy events. Neither is a free thermal optimization established by this corpus.

**Risk:** Quality reduction; experimental refresh requests temporarily produce no video. Keep thermal protection enabled. No game hook; normal recording terms apply.

## 8. Read the runtime whitelist/config before porting to HONOR 200 / 200 Pro

**Idea:** Discover the other firmware's actual exemption table and display/codec behavior rather than copying MagicPad offsets or assuming the same SoC policy.

**Evidence:** `AGP::DynamicFpsXmlParser::ParseVirtualDisplayConfig`, `binaries/libagp.so` at `0x206cb4`, reads child tag `vd` (constructed at `0x206cd8..0x206cfc`) and attribute `name` (string `0xc2e89`), then appends to `g_unControlVdList` at `0x206dc8..0x206e20`; log string `0x9aa3e` is `DynamicFpsXmlParser: Parseg_unControlVdList: %s`. The native dump path at `0x168a58..0x168abc` emits `g_unControlVdList[` (`0xa548f`) and `vdName=%s` (`0xbae5a`). Thus defaults can be supplemented by firmware XML. No corresponding whitelist entries were found in the stored AGP dumps; an empty dump is not proof the table is empty.

The baseline `getprop.txt:1081` says SDK **36**, and `:1065` / `:1249` say `user` / `ro.debuggable=0`. This is stronger identification than the “API Level 42 MagicOS” wording in `notes/investigation.md`; collect the real SDK on each target.

**Confidence:** **Confirmed by code** for XML extension/dump support on the supplied ELF. **Plausible** portability procedure; there is no HONOR 200 or 200 Pro firmware artifact in this corpus proving the token exists there.

**Experiment:** On each target, with its serial selected:

```bash
adb shell 'getprop ro.product.model; getprop ro.build.fingerprint; getprop ro.build.version.sdk; getprop ro.soc.model; getprop ro.board.platform'
adb shell service list | rg -i 'agp|display|media'
adb shell dumpsys AGPService | rg -A 20 -B 3 'g_unControlVdList|vdName'
adb shell 'find /system/etc /vendor/etc /product/etc /odm/etc -iname "*agp*" -o -iname "*high*freq*" 2>/dev/null'
adb pull /system/lib64/libagp.so /tmp/honor-target-libagp.so
sha256sum /tmp/honor-target-libagp.so
strings -t x /tmp/honor-target-libagp.so | rg 'EncodeVirtualTest|PreloadDisplay|test-vd|virtual_display_ls|g_unControlVdList|ParseVirtualDisplayConfig'
readelf -Ws /tmp/honor-target-libagp.so | c++filt | rg 'OnVirtualDisplayEventReceived|ParseVirtualDisplayConfig'
```

Read candidate XML files returned by `find` with `adb shell cat 'EXACT_PATH'`; a permission denial means unavailable, not absent. If `/system/lib64/libagp.so` is absent, locate the loaded path first with `adb shell 'ls /system/lib64/*agp* /vendor/lib64/*agp* /system_ext/lib64/*agp* 2>/dev/null'`. The standalone string `vd` is too common to validate by `strings` alone: trace its table initializer and consumer as in candidate 1. Inspect target ELF string xrefs to establish that the exemption branch still precedes the recording notification.

Run the probe's `list`, then `capture EncodeVirtualTest legacy 30 ...`, followed by a verified alternative token, using the same commands as candidates 1/4. Record physical refresh, game FPS, vote state, codec name/parameters and playback-only audio separately. Success: both policy layers remain bypassed, video decodes, audio is playback-only and USB lifecycle behavior is known. Failure: name present but unused, missing permission/API, a remaining DMD clamp, software codec fallback, or silence. A positive string match alone is not a compatibility result. Never reuse raw Binder transaction numbers from the MagicPad on another firmware.

**Risk:** Read-only inventory is low risk; active capture can trigger the cached 60 FPS policy or fail on hidden APIs. Vendor/SoC changes can invalidate assumptions independently. Check target-game recording terms; this research does not assess anti-cheat acceptance.

## Reproducibility appendix: standalone codec/display probe

This is proposed experiment code, not a tested device artifact or a change to the capture engine. It deliberately measures video only, writes raw HEVC, and has no networking/audio. Hidden display calls can fail on a different firmware. `list` creates/releases each hardware HEVC encoder sequentially; run it while the normal engine is stopped. An exception is a failed test, not a reason to substitute guessed keys.

Create `/tmp/BypassProbe.java` with the following contents **during the later experiment**:

```java
import android.content.*;
import android.media.*;
import android.os.*;
import android.view.Surface;
import java.io.*;
import java.lang.reflect.*;
import java.nio.ByteBuffer;

public class BypassProbe {
  public static void main(String[] a) throws Exception {
    if (a[0].equals("list")) {
      for (MediaCodecInfo ci : new MediaCodecList(MediaCodecList.ALL_CODECS).getCodecInfos()) {
        if (!ci.isEncoder() || !ci.isHardwareAccelerated()) continue;
        for (String mime : ci.getSupportedTypes()) {
          if (!mime.equalsIgnoreCase("video/hevc")) continue;
          MediaCodecInfo.CodecCapabilities cap = ci.getCapabilitiesForType(mime);
          System.out.println(ci.getName() + " complexity=" + cap.getEncoderCapabilities().getComplexityRange()
              + " default=" + cap.getDefaultFormat());
          MediaCodec c = MediaCodec.createByCodecName(ci.getName());
          try {
            for (String k : c.getSupportedVendorParameters()) {
              MediaCodec.ParameterDescriptor p = c.getParameterDescriptor(k);
              System.out.println(k + " type=" + (p == null ? "unknown" : p.getType()));
            }
          } finally { c.release(); }
        }
      }
      return;
    }
    // capture NAME legacy|REQUESTED_HZ FPS SECONDS DEVICE_OUTPUT [KEY:i|f:VALUE|-KEY ...]
    String name = a[1]; int fps = Integer.parseInt(a[3]);
    long durationNs = Long.parseLong(a[4]) * 1000000000L;
    Looper.prepare();
    Class<?> at = Class.forName("android.app.ActivityThread");
    Object thread = at.getMethod("systemMain").invoke(null);
    Context base = (Context) at.getMethod("getSystemContext").invoke(thread);
    Context ctx = new ContextWrapper(base) {
      public String getPackageName() { return "com.android.shell"; }
      public String getOpPackageName() { return "com.android.shell"; }
      public AttributionSource getAttributionSource() {
        return new AttributionSource.Builder(2000).setPackageName("com.android.shell").build();
      }
    };
    Class<?> dm = Class.forName("android.hardware.display.DisplayManager");
    Constructor<?> ctor = dm.getDeclaredConstructor(Context.class); ctor.setAccessible(true);
    Object manager = ctor.newInstance(ctx);
    MediaFormat f = MediaFormat.createVideoFormat("video/hevc", 1280, 800);
    f.setInteger("color-format", 0x7f000789); f.setInteger("bitrate", 4000000);
    f.setInteger("bitrate-mode", 2); f.setInteger("frame-rate", fps);
    f.setInteger("capture-rate", fps); f.setInteger("operating-rate", fps);
    f.setInteger("max-bframes", 0); f.setInteger("i-frame-interval", 2);
    f.setInteger("prepend-sps-pps-to-idr-frames", 1); f.setFloat("max-fps-to-encoder", fps);
    f.setInteger("priority", 0); f.setInteger("low-latency", 1); f.setInteger("latency", 0);
    f.setInteger("vendor.qti-ext-enc-low-latency.enable", 1);
    for (int j = 6; j < a.length; j++) {
      if (a[j].startsWith("-")) { f.removeKey(a[j].substring(1)); continue; }
      String[] kv = a[j].split(":", 3);
      if (kv[1].equals("i")) f.setInteger(kv[0], Integer.parseInt(kv[2]));
      else if (kv[1].equals("f")) f.setFloat(kv[0], Float.parseFloat(kv[2]));
      else throw new IllegalArgumentException("Use i or f after key");
    }
    MediaCodec c = MediaCodec.createByCodecName("c2.qti.hevc.encoder");
    Surface surface = null; Object vd = null; boolean started = false;
    try (FileOutputStream out = new FileOutputStream(a[5])) {
      System.out.println("requested=" + f);
      c.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
      System.out.println("input=" + c.getInputFormat());
      surface = c.createInputSurface(); c.start(); started = true;
      if (a[2].equals("legacy")) {
        vd = dm.getMethod("createVirtualDisplay", String.class, int.class, int.class,
            int.class, Surface.class, int.class).invoke(manager, name, 1280, 800, 400, surface, 2064);
      } else {
        Class<?> bc = Class.forName("android.hardware.display.VirtualDisplayConfig$Builder");
        Object b = bc.getConstructor(String.class, int.class, int.class, int.class)
            .newInstance(name, 1280, 800, 400);
        bc.getMethod("setFlags", int.class).invoke(b, 2064);
        bc.getMethod("setSurface", Surface.class).invoke(b, surface);
        bc.getMethod("setRequestedRefreshRate", float.class).invoke(b, Float.parseFloat(a[2]));
        Object cfg = bc.getMethod("build").invoke(b);
        vd = dm.getMethod("createVirtualDisplay", cfg.getClass()).invoke(manager, cfg);
      }
      if (vd == null) throw new IllegalStateException("No virtual display");
      System.out.println("display=" + vd);
      MediaCodec.BufferInfo bi = new MediaCodec.BufferInfo();
      int frames = 0; long bytes = 0; long start = System.nanoTime();
      while (System.nanoTime() - start < durationNs) {
        int ix = c.dequeueOutputBuffer(bi, 10000);
        if (ix == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) System.out.println("output=" + c.getOutputFormat());
        if (ix < 0) continue;
        try {
          if (bi.size > 0) {
            ByteBuffer buf = c.getOutputBuffer(ix);
            buf.position(bi.offset); buf.limit(bi.offset + bi.size);
            byte[] data = new byte[bi.size]; buf.get(data); out.write(data); bytes += data.length;
            if ((bi.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) frames++;
          }
        } finally { c.releaseOutputBuffer(ix, false); }
      }
      System.out.println("frames=" + frames + " bytes=" + bytes);
    } finally {
      try { if (vd != null) vd.getClass().getMethod("release").invoke(vd); }
      finally { try { if (started) c.stop(); } finally { c.release(); if (surface != null) surface.release(); } }
    }
  }
}
```

Compile outside the repository with an installed JDK, Android platform ≥35 and build-tools `d8`. Set the SDK path to its actual location:

```bash
PROBE_SDK="$HOME/Android/Sdk"
PROBE_DIR=$(mktemp -d /tmp/keephz-probe.XXXXXX)
mkdir -p "$PROBE_DIR/classes" "$PROBE_DIR/dex"
javac -source 8 -target 8 -cp "$PROBE_SDK/platforms/android-35/android.jar" -d "$PROBE_DIR/classes" /tmp/BypassProbe.java
"$PROBE_SDK/build-tools/35.0.0/d8" --min-api 31 --lib "$PROBE_SDK/platforms/android-35/android.jar" --output "$PROBE_DIR/dex" "$PROBE_DIR"/classes/*.class
jar cf "$PROBE_DIR/bypass-probe.jar" -C "$PROBE_DIR/dex" classes.dex
adb push "$PROBE_DIR/bypass-probe.jar" /data/local/tmp/bypass-probe.jar
```

For portability, replace the exact codec name only with a hardware HEVC encoder reported by `list`; a software fallback invalidates a thermal comparison. Probe output of a requested key in the input format is not proof of implementation support: compare advertised parameters, output formats/logcat and actual behavior. Short benchmark results require replication in the full audio/network engine.

## Dead ends

- **Requested 30 Hz VirtualDisplay as a ready fix:** already failed with and without the Surface frame-rate hint; only audio arrived (device A/B, 2026-08-31 21:05, private notes). The builder-0 control above diagnoses the boundary; it does not overturn that result.
- **A separate display group as the success criterion:** `notes/investigation.md`, §7, records group 0 even on working baseline v10. Judge absent synchronized votes, physical refresh and game FPS, not an assumed `displayGroupId=1`.
- **Native TLS pairing or Shizuku alone guarantees survival:** contradicted by later `docs/WIRELESS_RECORDING.md:10` and the 18:13 device-session entry. Post-event launch and daemon telemetry remain separate, untested questions. `nohup`/`setsid` do not prove survival against daemon/cgroup/UID cleanup.
- **`agp.virtual.display.cts` is another display whitelist token:** code at `0x16e2c4..0x16e368` uses string `0xb9cd3` on the already-exempt `EncodeVirtualTest` branch for a subsequent package/state action. This is not another match in `g_unControlVdList`; renaming a display to this string has no demonstrated exemption.
- **`persist.sys.*-override` disables synchronization on this production build:** `decompiled/services/sources/com/android/server/display/feature/DisplayManagerFlags.java:485` returns the flag supplier value before reading overrides unless ENG/USERDEBUG. Flags are also cached (`:469`). Snapshot has `ro.build.type=user`, `ro.debuggable=0`; this is not a shell-accessible override on the supplied build.
- **`dumpsys media.codec` in saved device dumps supplies vendor keys:** every saved output is `Can't find service: media.codec`. Use codec introspection, service discovery and available XML, as candidate 4 specifies.
- **Original intra-refresh burst reduction is a new finding:** already documented in `notes/investigation.md`, §5. Later device-session notes (2026-08-30 18:54) and current encoder code restore periodic IDR for recovery. Removing all IDRs trades away random access; parameter sets alone do not reconstruct reference pictures for a late joiner.
- **More probe bytes, shifted config PTS, PAT/PMT replacement, or enlarging the relay queue alone fixes the archived black-video fixture:** excluded by `results/wireless-wip/README.md`, §4. Its 12/25 MB captures still failed; config bytes and PAT/PMT matched. Current relay changes require fresh live validation rather than treating the old dossier as current source truth.
- **AudioSource 9/UNPROCESSED is playback capture; HONOR projection APIs supply shell authorization:** rejected by `notes/investigation.md`, §§6A/6F. Source 9 captured microphone input; `MediaProjectionManagerEx` returned null or permission failure. `pm grant MANAGE_MEDIA_PROJECTION` was rejected. Keep the working AudioPolicy UID loopback.
- **`am instrument` or a `cmd` callback automatically becomes a system-owned privileged recorder:** no supported launch path with retained shell capture permission was established. A system service invoking a callback does not transfer its UID to the callback process. The supplied Android app uses a different capture/permission path; no evidence here supports promising both USB independence and the shell bypass through instrumentation.
- **HONOR's USB P2P service is an available no-cost transport shortcut:** its tethering/interface methods in this firmware are false-return stubs, despite RNDIS-function methods existing. Use standard tethering and measure it.
- **AOA is automatically faster/cooler than ADB or RNDIS:** no local compatible receiver, benchmark or verified HONOR accessory configuration supports that claim. It would require USB role/accessory setup plus host/device transport work; not promoted to a candidate on present evidence.
- **ImageReader discard, rapid `setSurface` cycling, lower bitrate, ROI or forcing thermal status can be credited with free power savings:** not demonstrated. Discard can retain composition cost; surfaces can toggle display state; bitrate/QP may primarily change quality. Keep thermal protection active and measure each supported change.

### Evidence identity

Offsets above apply only to the supplied files. SHA-256:

```text
binaries/libagp.so             270e13e27050d52a3d06832f3affc649a8ef597c33bc11364cabf03ce2c61e59
framework/services.jar        c1651183fad0b8c75f9c44b59b41f8436d5724f47a597a36771fce6a7d5ad097
framework/services-magic.jar  bbb7bc3080e6ce14cc6e65ab768891cbf4d2965e6aef2ec3a9e927ec59d0bf70
framework/framework.jar       a2982fb9f3a9b657237cd364d02aacb40bc136bb34c17278415ca88b3700ff3f
```

Native claims were checked using the existing `.venv` capstone/pyelftools and `tools/research/disasm_sym.py` / `disasm_addr.py`; DEX claims by read-only ZIP/DEX parsing with instruction widths and symbol-reference resolution. No binary contents were copied here beyond short identifying strings and offsets. The capture probe was reviewed against the local DEX API signatures but not compiled or run in this research-only session.
