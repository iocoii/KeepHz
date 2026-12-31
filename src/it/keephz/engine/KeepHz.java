package it.keephz.engine;

import android.content.Context;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.os.Bundle;
import java.io.OutputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

public class KeepHz {
    private static volatile boolean running = true;
    private static Object virtualDisplay = null;
    private static Object videoCodec = null;
    private static Class<?> mcClass = null;

    // Multi-Client Video Broadcast (Port 12345)
    private static final List<OutputStream> videoClients = new CopyOnWriteArrayList<>();
    private static volatile byte[] cachedCodecConfig = null;
    /** Playback frames the mixer had already rendered when the last block was read. */
    private static volatile long audioQueueFrames;

    // Playback-only audio and unified timestamped MPEG-TS output (Port 12347)
    private static PlaybackAudioCapture playbackCapture = null;
    private static MediaCodec audioCodec = null;
    private static MpegTsMuxer tsMuxer = null;
    private static WirelessSink wirelessSink = null;

    public static void main(String[] args) {
        System.out.println("================================================================");
        System.out.println("   KeepHz Multi-Client A/V Capture Engine (HEVC + AAC-LC)   ");
        System.out.println("================================================================");

        try {
            int videoPort = 12345;
            int obsPort = 12347;
            int width = 1920;
            int height = 1200;
            int fps = 60;       // Default recommended: 60 FPS
            int bitrate = 0;    // 0 = auto
            int audioTargetUid = -1; // -1 = all USAGE_MEDIA playback
            long audioCompensationUs = 0; // subtracted from playback PTS (device A/V skew)
            double audioGainDb = 0;     // the loopback tap is post-volume, so this lifts the feed

            if (args.length >= 1 && !args[0].isEmpty()) videoPort = Integer.parseInt(args[0]);
            if (args.length >= 3 && !args[1].isEmpty() && !args[2].isEmpty()) {
                width = Integer.parseInt(args[1]);
                height = Integer.parseInt(args[2]);
            }
            if (args.length >= 4 && !args[3].isEmpty()) fps = Integer.parseInt(args[3]);
            if (args.length >= 5 && !args[4].isEmpty()) bitrate = Integer.parseInt(args[4]);
            if (args.length >= 6 && !args[5].isEmpty()) obsPort = Integer.parseInt(args[5]);
            if (args.length >= 7 && !args[6].isEmpty()) audioTargetUid = Integer.parseInt(args[6]);
            if (args.length >= 8 && !args[7].isEmpty()) audioCompensationUs = Long.parseLong(args[7]);
            if (args.length >= 9 && !args[8].isEmpty()) audioGainDb = Double.parseDouble(args[8]);

            // Wireless transport is opt-in and appended last, so the existing
            // USB invocation stays byte-for-byte valid: empty host or port 0
            // disables it entirely.
            String wirelessHost = "";
            int wirelessPort = 0;
            if (args.length >= 10 && !args[9].isEmpty()) wirelessHost = args[9].trim();
            if (wirelessHost.equals("-")) wirelessHost = "";   // positional placeholder
            if (args.length >= 11 && !args[10].isEmpty()) wirelessPort = Integer.parseInt(args[10]);

            String mode = args.length >= 12 ? args[11] : "usb";
            if (!mode.equals("usb") && !mode.equals("lan") && !mode.equals("benchmark")) {
                throw new IllegalArgumentException("Expected usb, lan or benchmark mode");
            }
            boolean benchmark = mode.equals("benchmark");
            if (benchmark && wirelessPort != 0) {
                throw new IllegalArgumentException("Benchmark mode is USB-only");
            }
            InetAddress bindAddress = InetAddress.getByName(mode.equals("lan") ? "0.0.0.0" : "127.0.0.1");

            // Ablation switch for the controlled experiment: the bypass has exactly two
            // parts and either can be turned off without touching anything else.
            String ablation = args.length >= 13 && !args[12].isEmpty() ? args[12].trim() : "full";
            if (!java.util.Set.of("full", "noname", "nogroup", "none").contains(ablation)
                    && !ablation.startsWith("name:") && !ablation.startsWith("flags:")) {
                throw new IllegalArgumentException("Expected bypass full, noname, nogroup or none");
            }
            String displayName = ablation.equals("noname") || ablation.equals("none")
                    ? "KeepHzAblation" : "EncodeVirtualTest";
            int vdFlags = ablation.equals("nogroup") || ablation.equals("none") ? 16 : 2064;
            // Probe arms: "name:<display name>" tries another whitelist token, "flags:<n>" tries
            // other display flags under a name that is certainly not whitelisted.
            if (ablation.startsWith("name:")) displayName = ablation.substring(5);
            if (ablation.startsWith("flags:")) {
                displayName = "KeepHzAblation";
                vdFlags = Integer.parseInt(ablation.substring(6));
            }
            // AOSP VirtualDisplayAdapter answers getRefreshRate() with the *requested* rate, or 60.0f
            // when none was requested (VirtualDisplayAdapter.REFRESH_RATE). A virtual display built
            // through the legacy five-argument call therefore presents at 60 Hz by construction,
            // whatever the panel does. 0 keeps the legacy call so the two can be compared.
            int requestedRefresh = 0;
            if (args.length >= 14 && !args[13].isEmpty()) requestedRefresh = Integer.parseInt(args[13]);
            if (requestedRefresh < 0 || requestedRefresh > 240) {
                throw new IllegalArgumentException("Requested refresh must be 0 (legacy) or 1..240");
            }

            // Auto bitrate calculation based on FPS
            if (bitrate <= 0) {
                if (fps <= 30) {
                    bitrate = 10000000; // 10 Mbps for 30 FPS
                } else if (fps <= 60) {
                    bitrate = 20000000; // 20 Mbps for 60 FPS (Recommended)
                } else {
                    bitrate = 30000000; // 30 Mbps for 120 FPS
                }
            }

            System.out.println(String.format("[*] Video Config: %dx%d @ %d FPS | Bitrate: %.1f Mbps | TCP Video: %d",
                    width, height, fps, (bitrate / 1000000.0), videoPort));
            if (!benchmark) System.out.println(String.format("[*] Audio Config: playback-only AAC-LC Stereo @ 48 kHz (128 kbps) | Unified MPEG-TS: %d | PTS compensation: %d us | pre-encoder gain: %+.1f dB", obsPort, audioCompensationUs, audioGainDb));
            System.out.println("[*] Wireless Config: " + (wirelessPort > 0 && !wirelessHost.isEmpty()
                    ? "OUTBOUND TS -> " + wirelessHost + ":" + wirelessPort
                    : "disabled (USB / adb forward only)"));
            System.out.println("[*] Panel refresh and app present rate must be measured independently.");

            // Teardown hook
            Runtime.getRuntime().addShutdownHook(new Thread(() -> {
                running = false;
                cleanup();
            }));

            Class.forName("android.os.Looper").getMethod("prepare").invoke(null);

            // ShellContext proxy (UID 2000)
            Class<?> atClass = Class.forName("android.app.ActivityThread");
            Object atInstance = atClass.getMethod("systemMain").invoke(null);
            Context sysContext = (Context) atClass.getMethod("getSystemContext").invoke(atInstance);
            ShellContext shellContext = new ShellContext(sysContext);
            System.out.println("[+] ShellContext registered: " + shellContext.getPackageName());

            // ==========================================
            // 1. VIDEO CAPTURE INITIALIZATION (HEVC)
            // ==========================================
            Class<?> mfClass = Class.forName("android.media.MediaFormat");
            Method createVideoFormat = mfClass.getMethod("createVideoFormat", String.class, int.class, int.class);
            Object vFormat = createVideoFormat.invoke(null, "video/hevc", width, height);

            Method setInteger = mfClass.getMethod("setInteger", String.class, int.class);
            Method setFloat = mfClass.getMethod("setFloat", String.class, float.class);

            setInteger.invoke(vFormat, "color-format", 0x7F000789); // COLOR_FormatSurface
            setInteger.invoke(vFormat, "bitrate", bitrate);
            setInteger.invoke(vFormat, "bitrate-mode", 2); // BITRATE_MODE_CBR
            setInteger.invoke(vFormat, "frame-rate", fps);
            setInteger.invoke(vFormat, "capture-rate", fps);
            setInteger.invoke(vFormat, "operating-rate", fps);
            setInteger.invoke(vFormat, "max-bframes", 0); // Strictly no B-frames
            setInteger.invoke(vFormat, "prepend-sps-pps-to-idr-frames", 1); // Prepend VPS/SPS/PPS to IDR
            setInteger.invoke(vFormat, "priority", 0); // Realtime priority
            setInteger.invoke(vFormat, "low-latency", 1); // AOSP low-latency mode
            setInteger.invoke(vFormat, "latency", 0);
            setInteger.invoke(vFormat, "vendor.qti-ext-enc-low-latency.enable", 1); // Snapdragon hardware low latency

            // A local preview joins after the recorder is already live. It needs a
            // real random-access picture, not only rolling intra-refresh columns,
            // otherwise ffplay shows vertical corruption indefinitely. A two-second
            // hardware IDR cadence is the smallest reliable recovery window while
            // CBR keeps radio throughput bounded.
            try {
                setInteger.invoke(vFormat, "i-frame-interval", 2);
                System.out.println("[+] Periodic random-access frame: every 2 seconds");
            } catch (Throwable t) {
                setInteger.invoke(vFormat, "i-frame-interval", 3);
            }

            // Pre-encoder frame limiting via GraphicBufferSource
            try {
                setFloat.invoke(vFormat, "max-fps-to-encoder", fps * 1.25f);
                System.out.println("[+] GraphicBufferSource pre-encoder max-fps set to: " + fps * 1.25f);
            } catch (Throwable t) {
                System.out.println("[-] Warning: max-fps-to-encoder could not be set: " + t.getMessage());
            }

            mcClass = Class.forName("android.media.MediaCodec");
            Method createByCodecName = mcClass.getMethod("createByCodecName", String.class);
            try {
                videoCodec = createByCodecName.invoke(null, "c2.qti.hevc.encoder");
                System.out.println("[+] Hardware HEVC encoder initialized: c2.qti.hevc.encoder");
            } catch (Throwable t) {
                Method createEncoderByType = mcClass.getMethod("createEncoderByType", String.class);
                videoCodec = createEncoderByType.invoke(null, "video/hevc");
                System.out.println("[+] Fallback HEVC encoder initialized: " + videoCodec);
            }

            Method configure = mcClass.getMethod("configure", mfClass, Class.forName("android.view.Surface"), Class.forName("android.media.MediaCrypto"), int.class);
            configure.invoke(videoCodec, vFormat, null, null, 1);

            Method createInputSurface = mcClass.getMethod("createInputSurface");
            Object inputSurface = createInputSurface.invoke(videoCodec);
            System.out.println("[+] Video Input Surface created: " + inputSurface);
            Method startVideoCodec = mcClass.getMethod("start");
            startVideoCodec.invoke(videoCodec);
            System.out.println("[+] Video MediaCodec started successfully!");

            // Isolated VirtualDisplay (OWN_DISPLAY_GROUP 2048 | AUTO_MIRROR 16 = 2064)
            Class<?> dmClass = Class.forName("android.hardware.display.DisplayManager");
            Constructor<?> dmCtor = dmClass.getDeclaredConstructor(Context.class);
            dmCtor.setAccessible(true);
            Object dmInstance = dmCtor.newInstance(shellContext);

            // MagicOS exposes API 34 requested-refresh VirtualDisplays, but a
            // requested 30 Hz mode produces no mirrored frames on this tablet.
            // Keep the proven legacy mirror; GraphicBufferSource still limits
            // delivery to the 30 FPS encoder without breaking capture.
            Class<?> surfaceClass = Class.forName("android.view.Surface");
            boolean created = false;
            if (requestedRefresh > 0) {
                try {
                    Class<?> configClass = Class.forName("android.hardware.display.VirtualDisplayConfig");
                    Class<?> builderClass = Class.forName("android.hardware.display.VirtualDisplayConfig$Builder");
                    Object builder = builderClass.getConstructor(String.class, int.class, int.class, int.class)
                            .newInstance(displayName, width, height, 400);
                    builderClass.getMethod("setFlags", int.class).invoke(builder, vdFlags);
                    builderClass.getMethod("setRequestedRefreshRate", float.class)
                            .invoke(builder, (float) requestedRefresh);
                    builderClass.getMethod("setSurface", surfaceClass).invoke(builder, inputSurface);
                    Object config = builderClass.getMethod("build").invoke(builder);
                    Method createFromConfig = dmClass.getMethod("createVirtualDisplay", configClass);
                    virtualDisplay = createFromConfig.invoke(dmInstance, config);
                    created = true;
                    System.out.println("[+] VirtualDisplay from config: name=" + displayName + " flags=" + vdFlags
                            + " requestedRefresh=" + requestedRefresh + " Hz (" + virtualDisplay + ")");
                } catch (Throwable t) {
                    System.out.println("[-] VirtualDisplayConfig unsupported here (" + t + "), falling back to legacy");
                }
            }
            if (!created) {
                Method createVD = dmClass.getMethod("createVirtualDisplay", String.class, int.class, int.class, int.class, surfaceClass, int.class);
                virtualDisplay = createVD.invoke(dmInstance, displayName, width, height, 400, inputSurface, vdFlags);
                System.out.println("[+] VirtualDisplay legacy (no requested refresh, AOSP default 60 Hz): name="
                        + displayName + " flags=" + vdFlags + " (" + virtualDisplay + ")");
            }

            Method setParameters = mcClass.getMethod("setParameters", Bundle.class);

            // Start Video ServerSocket and background Accept thread
            ServerSocket videoServer = new ServerSocket();
            videoServer.setReuseAddress(true);
            videoServer.bind(new InetSocketAddress(bindAddress, videoPort));
            System.out.println("[+] Video Server listening on port " + videoPort + "...");

            Thread videoAcceptThread = new Thread(() -> {
                while (running && !videoServer.isClosed()) {
                    try {
                        Socket s = videoServer.accept();
                        s.setTcpNoDelay(true);
                        s.setSendBufferSize(2 * 1024 * 1024);
                        System.out.println("[+] New video client connected from " + s.getRemoteSocketAddress());
                        OutputStream out = s.getOutputStream();

                        if (cachedCodecConfig != null && cachedCodecConfig.length > 0) {
                            try {
                                out.write(cachedCodecConfig, 0, cachedCodecConfig.length);
                                out.flush();
                                System.out.println("[+] Sent cached VPS/SPS/PPS header (" + cachedCodecConfig.length + " bytes) to video client.");
                            } catch (Throwable ignored) {}
                        }

                        try {
                            Bundle syncParams = new Bundle();
                            syncParams.putInt("request-sync", 0);
                            setParameters.invoke(videoCodec, syncParams);
                            System.out.println("[+] IDR Keyframe requested for new video client.");
                        } catch (Throwable ignored) {}

                        videoClients.add(out);
                        System.out.println("[*] Active video clients: " + videoClients.size());
                    } catch (Throwable t) {
                        if (!running) break;
                    }
                }
            });
            videoAcceptThread.setDaemon(true);
            videoAcceptThread.start();

            // ==========================================
            // 2. PLAYBACK-ONLY AUDIO + UNIFIED MPEG-TS
            // ==========================================
            // This path is an AudioPolicy loopback of players, not a microphone
            // AudioRecord source. It follows the Android 13+ scrcpy approach.
            if (!benchmark) {
                playbackCapture = PlaybackAudioCapture.create(shellContext, audioTargetUid);
                System.out.println("[+] Playback-only AudioPolicy capture active (48 kHz Stereo, no microphone). UID filter=" + audioTargetUid);

                android.media.MediaFormat aFormat = android.media.MediaFormat.createAudioFormat(
                        android.media.MediaFormat.MIMETYPE_AUDIO_AAC,
                        PlaybackAudioCapture.SAMPLE_RATE, PlaybackAudioCapture.CHANNELS);
                aFormat.setInteger(android.media.MediaFormat.KEY_AAC_PROFILE,
                        MediaCodecInfo.CodecProfileLevel.AACObjectLC);
                aFormat.setInteger(android.media.MediaFormat.KEY_BIT_RATE, 128000);
                aFormat.setInteger(android.media.MediaFormat.KEY_MAX_INPUT_SIZE, 16384);

                audioCodec = MediaCodec.createEncoderByType(android.media.MediaFormat.MIMETYPE_AUDIO_AAC);
                audioCodec.configure(aFormat, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
                audioCodec.start();
                System.out.println("[+] Audio AAC-LC MediaCodec encoder started.");

            }
            tsMuxer = new MpegTsMuxer(!benchmark, !benchmark);
            final MpegTsMuxer activeMuxer = tsMuxer;
            final int unifiedPort = obsPort;
            final long audioCompUs = audioCompensationUs;
            final double audioGain = Math.pow(10.0, audioGainDb / 20.0);
            ServerSocket tsServer = new ServerSocket();
            tsServer.setReuseAddress(true);
            tsServer.bind(new InetSocketAddress(bindAddress, unifiedPort));
            System.out.println("[+] Unified timestamped MPEG-TS server listening on port " + unifiedPort + "...");

            // When the display is frozen the encoder emits nothing at all, so "replay the
            // cached IDR when a frame goes out" would never fire. This timer pushes the
            // catch-up picture for clients that joined into silence: 10 Hz polling, and it
            // costs nothing while nobody is waiting.
            Thread catchUpThread = new Thread(() -> {
                while (running && !tsServer.isClosed()) {
                    try {
                        Thread.sleep(100);
                        if (activeMuxer != null && activeMuxer.catchUpPending()) {
                            activeMuxer.sendCatchUp();
                        }
                    } catch (InterruptedException e) {
                        return;
                    } catch (Throwable t) {
                        // a client that vanished mid-write is not worth stopping the timer
                    }
                }
            }, "keephz-catchup");
            catchUpThread.setDaemon(true);
            catchUpThread.start();

            Thread tsAcceptThread = new Thread(() -> {
                while (running && !tsServer.isClosed()) {
                    try {
                        Socket socket = tsServer.accept();
                        socket.setTcpNoDelay(true);
                        socket.setSendBufferSize(2 * 1024 * 1024);
                        activeMuxer.addClient(socket);
                        // Do not emit parameter sets as a stand-alone PES: FFmpeg
                        // treats it as a picture with the same DTS as the next frame,
                        // producing duplicate timestamps and visible stutter. The
                        // sync request below yields a complete IDR with VPS/SPS/PPS.
                        System.out.println("[+] Unified A/V client connected: " + socket.getRemoteSocketAddress());
                        try {
                            Bundle syncParams = new Bundle();
                            syncParams.putInt("request-sync", 0);
                            setParameters.invoke(videoCodec, syncParams);
                        } catch (Throwable ignored) {}
                    } catch (Throwable t) {
                        if (!running) break;
                    }
                }
            }, "keephz-ts-accept");
            tsAcceptThread.setDaemon(true);
            tsAcceptThread.start();

            // Optional Wi-Fi transport: the tablet dials the receiver PC, so
            // media stops depending on adb forward. It is just one more muxer
            // sink fed with the same bytes and the same timestamps, which is
            // why USB clients keep working unchanged alongside it.
            if (wirelessPort > 0 && !wirelessHost.isEmpty()) {
                wirelessSink = new WirelessSink(wirelessHost, wirelessPort, () -> {
                    try {
                        Bundle syncParams = new Bundle();
                        syncParams.putInt("request-sync", 0);
                        setParameters.invoke(videoCodec, syncParams);
                    } catch (Throwable ignored) {
                    }
                });
                tsMuxer.addClient(wirelessSink);
                System.out.println("[+] Wireless outbound TS sink added -> " + wirelessSink.getTarget());
            }

            Thread audioLoopThread = new Thread(() -> {
                byte[] pcmBuffer = new byte[4096];
                MediaCodec.BufferInfo audioInfo = new MediaCodec.BufferInfo();
                while (running) {
                    try {
                        PlaybackAudioCapture.ReadResult captured = playbackCapture.read(pcmBuffer);
                        if (captured.size > 0) {
                            int inputIndex = audioCodec.dequeueInputBuffer(10000);
                            if (inputIndex >= 0) {
                                ByteBuffer input = audioCodec.getInputBuffer(inputIndex);
                                input.clear();
                                if (audioGain != 1.0) {
                                    // Pre-encoder gain with hard clipping guard: keeps the OBS
                                    // feed hot while the tablet stays on headphones/low volume.
                                    for (int i = 0; i + 1 < captured.size; i += 2) {
                                        int sample = (pcmBuffer[i] & 0xff) | (pcmBuffer[i + 1] << 8);
                                        sample = (int) Math.round(sample * audioGain);
                                        if (sample > 32767) sample = 32767;
                                        else if (sample < -32768) sample = -32768;
                                        pcmBuffer[i] = (byte) sample;
                                        pcmBuffer[i + 1] = (byte) (sample >> 8);
                                    }
                                }
                                input.put(pcmBuffer, 0, captured.size);
                                audioQueueFrames = captured.queueFrames;
                                long audioPtsUs = captured.presentationTimeUs - audioCompUs;
                                if (audioPtsUs < 0) audioPtsUs = captured.presentationTimeUs;
                                audioCodec.queueInputBuffer(inputIndex, 0, captured.size, audioPtsUs, 0);
                            }
                        }

                        int outputIndex = audioCodec.dequeueOutputBuffer(audioInfo, 0);
                        while (outputIndex >= 0) {
                            ByteBuffer output = audioCodec.getOutputBuffer(outputIndex);
                            if (audioInfo.size > 0 && output != null
                                    && (audioInfo.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                                output.position(audioInfo.offset);
                                output.limit(audioInfo.offset + audioInfo.size);
                                int adtsLength = audioInfo.size + 7;
                                byte[] adts = new byte[adtsLength];
                                adts[0] = (byte) 0xff;
                                adts[1] = (byte) 0xf1;
                                adts[2] = (byte) 0x4c; // AAC-LC, 48 kHz, stereo
                                adts[3] = (byte) (0x80 | (adtsLength >> 11));
                                adts[4] = (byte) ((adtsLength & 0x7ff) >> 3);
                                adts[5] = (byte) (((adtsLength & 7) << 5) | 0x1f);
                                adts[6] = (byte) 0xfc;
                                output.get(adts, 7, audioInfo.size);
                                activeMuxer.writeAudio(adts, 0, adts.length,
                                        audioInfo.presentationTimeUs);
                            }
                            audioCodec.releaseOutputBuffer(outputIndex, false);
                            outputIndex = audioCodec.dequeueOutputBuffer(audioInfo, 0);
                        }
                    } catch (Throwable t) {
                        if (running) {
                            System.err.println("[-] Playback audio loop error: " + t);
                        }
                    }
                }
            }, "keephz-playback-audio");
            audioLoopThread.setDaemon(true);
            if (!benchmark) audioLoopThread.start();

            // ==========================================
            // 3. MAIN VIDEO CAPTURE LOOP
            // ==========================================
            Class<?> biClass = Class.forName("android.media.MediaCodec$BufferInfo");
            Object bufferInfo = biClass.getConstructor().newInstance();

            Method dequeueOutputBuffer = mcClass.getMethod("dequeueOutputBuffer", biClass, long.class);
            Method getOutputBuffer = mcClass.getMethod("getOutputBuffer", int.class);
            Method releaseOutputBuffer = mcClass.getMethod("releaseOutputBuffer", int.class, boolean.class);

            java.lang.reflect.Field sizeField = biClass.getField("size");
            java.lang.reflect.Field offsetField = biClass.getField("offset");
            java.lang.reflect.Field flagsField = biClass.getField("flags");
            java.lang.reflect.Field presentationTimeUsField = biClass.getField("presentationTimeUs");

            byte[] transferBuffer = new byte[1024 * 1024];
            long frameCount = 0;
            long byteCount = 0;
            long lastFpsTime = android.os.SystemClock.elapsedRealtime();
            // Periodic IDRs carry their own VPS/SPS/PPS. Never send codec config
            // as a separate access unit: it is not a picture and duplicate PTS/DTS
            // causes choppy MKV playback after stream copy.

            System.out.println(String.format("[*] KeepHz A/V capture active @ %d FPS target...", fps));

            while (running) {
                int outIndex = (int) dequeueOutputBuffer.invoke(videoCodec, bufferInfo, 5000L);
                if (outIndex >= 0) {
                    int size = sizeField.getInt(bufferInfo);
                    int offset = offsetField.getInt(bufferInfo);
                    int flags = flagsField.getInt(bufferInfo);
                    long videoPtsUs = presentationTimeUsField.getLong(bufferInfo);

                    boolean isConfig = (flags & 2) != 0;

                    ByteBuffer outputBuffer = (ByteBuffer) getOutputBuffer.invoke(videoCodec, outIndex);
                    if (size > 0 && outputBuffer != null) {
                        outputBuffer.position(offset);
                        outputBuffer.limit(offset + size);

                        if (size > transferBuffer.length) {
                            transferBuffer = new byte[size + 65536];
                        }
                        outputBuffer.get(transferBuffer, 0, size);

                        if (isConfig) {
                            cachedCodecConfig = Arrays.copyOf(transferBuffer, size);
                            System.out.println("[+] Cached new Codec Config (VPS/SPS/PPS): " + size + " bytes");
                        }

                        // Frozen raw-HEVC broadcast path remains unchanged.
                        for (OutputStream os : videoClients) {
                            try {
                                os.write(transferBuffer, 0, size);
                                os.flush();
                            } catch (Throwable t) {
                                videoClients.remove(os);
                            }
                        }

                        // Codec-config buffers are not pictures. QTI repeats the
                        // headers inside every periodic IDR, so mux only real access
                        // units and preserve one strictly monotonic timestamp each.
                        if (tsMuxer != null && !isConfig) {
                            tsMuxer.writeVideo(transferBuffer, 0, size, videoPtsUs);
                        }

                        if (!isConfig && (flags & MediaCodec.BUFFER_FLAG_PARTIAL_FRAME) == 0) frameCount++;
                        byteCount += size;

                        long now = android.os.SystemClock.elapsedRealtime();
                        if (now - lastFpsTime >= 1000) {
                            double actualFps = (frameCount * 1000.0) / (now - lastFpsTime);
                            double actualMbps = (byteCount * 8.0) / ((now - lastFpsTime) * 1000.0);
                            System.out.println(String.format("[KeepHz] A/V Active: %.1f FPS | Video: %.2f Mbps | Clients: raw=%d unified=%d | AudioLag: %.1f ms",
                                    actualFps, actualMbps, videoClients.size(),
                                    tsMuxer != null ? tsMuxer.clientCount() : 0,
                                    audioQueueFrames * 1000.0 / 48000.0));
                            if (wirelessSink != null) {
                                System.out.println("[KeepHz] " + wirelessSink.describe());
                            }
                            frameCount = 0;
                            byteCount = 0;
                            lastFpsTime = now;
                        }
                    }
                    releaseOutputBuffer.invoke(videoCodec, outIndex, false);
                }
            }

            videoServer.close();
            tsServer.close();
            cleanup();
        } catch (Throwable t) {
            t.printStackTrace();
            cleanup();
        }
    }

    private static synchronized void cleanup() {
        System.out.println("[*] Cleaning up KeepHz resources...");
        for (OutputStream os : videoClients) {
            try { os.close(); } catch (Throwable ignored) {}
        }
        videoClients.clear();

        try {
            if (wirelessSink != null) {
                wirelessSink.close();
                wirelessSink = null;
            }
        } catch (Throwable ignored) {}

        try {
            if (tsMuxer != null) {
                tsMuxer.close();
                tsMuxer = null;
            }
        } catch (Throwable ignored) {}

        try {
            if (playbackCapture != null) {
                playbackCapture.close();
                playbackCapture = null;
                System.out.println("[+] Playback-only AudioPolicy capture released.");
            }
        } catch (Throwable ignored) {}

        try {
            if (audioCodec != null) {
                audioCodec.stop();
                audioCodec.release();
                audioCodec = null;
                System.out.println("[+] Audio MediaCodec released.");
            }
        } catch (Throwable ignored) {}

        try {
            if (virtualDisplay != null) {
                virtualDisplay.getClass().getMethod("release").invoke(virtualDisplay);
                virtualDisplay = null;
                System.out.println("[+] VirtualDisplay released.");
            }
        } catch (Throwable ignored) {}

        try {
            if (videoCodec != null && mcClass != null) {
                mcClass.getMethod("stop").invoke(videoCodec);
                mcClass.getMethod("release").invoke(videoCodec);
                videoCodec = null;
                System.out.println("[+] Video MediaCodec released.");
            }
        } catch (Throwable ignored) {}
        System.out.println("[+] Cleanup complete.");
    }
}
