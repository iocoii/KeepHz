package com.honor.keephzapp;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioPlaybackCaptureConfiguration;
import android.media.AudioRecord;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;
import android.view.Surface;

import com.honor.bypass.MpegTsMuxer;

import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.util.Arrays;

public final class CaptureService extends Service {
    public static final String ACTION_START = "com.honor.keephzapp.START";
    public static final String ACTION_STOP = "com.honor.keephzapp.STOP";
    public static final String EXTRA_RESULT_CODE = "result_code";
    public static final String EXTRA_RESULT_DATA = "result_data";
    private static final String TAG = "KeepHzApp";
    private static final int WIDTH = 1920;
    private static final int HEIGHT = 1200;
    private static final int FPS = 60;
    private static final int VIDEO_BITRATE = 10_000_000;
    private static final int PORT = 12347;
    private static final int SAMPLE_RATE = 48_000;
    private static final int CHANNELS = 2;

    private volatile boolean running;
    private MediaProjection projection;
    private VirtualDisplay virtualDisplay;
    private MediaCodec videoCodec;
    private MediaCodec audioCodec;
    private Surface inputSurface;
    private AudioRecord audioRecord;
    private ServerSocket server;
    private MpegTsMuxer muxer;
    private byte[] codecConfig;

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) return START_NOT_STICKY;
        if (ACTION_STOP.equals(intent.getAction())) {
            stopCapture();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!ACTION_START.equals(intent.getAction()) || running) return START_NOT_STICKY;

        startForeground(120, buildNotification("Avvio cattura…"));
        int resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, 0);
        Intent resultData = intent.getParcelableExtra(EXTRA_RESULT_DATA, Intent.class);
        try {
            MediaProjectionManager manager = (MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE);
            projection = manager.getMediaProjection(resultCode, resultData);
            if (projection == null) throw new IllegalStateException("MediaProjection nulla");
            projection.registerCallback(new MediaProjection.Callback() {
                @Override public void onStop() { stopCapture(); stopSelf(); }
            }, new Handler(Looper.getMainLooper()));
            startCapture();
            ((NotificationManager) getSystemService(NOTIFICATION_SERVICE)).notify(120, buildNotification("REC • TCP :12347 • 1920×1200@60"));
        } catch (Throwable t) {
            Log.e(TAG, "Avvio fallito", t);
            stopCapture();
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private Notification buildNotification(String text) {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        NotificationChannel channel = new NotificationChannel("keephz", "KeepHz", NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("Cattura schermo e audio per la registrazione wireless");
        nm.createNotificationChannel(channel);
        Intent open = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this, "keephz")
                .setSmallIcon(android.R.drawable.presence_video_online)
                .setContentTitle("KeepHz Wireless")
                .setContentText(text)
                .setOngoing(true)
                .setContentIntent(pi)
                .build();
    }

    private void startCapture() throws Exception {
        running = true;
        muxer = new MpegTsMuxer();
        startServer();
        startVideo();
        startAudio();
    }

    private void startServer() throws Exception {
        server = new ServerSocket();
        server.setReuseAddress(true);
        server.bind(new InetSocketAddress(PORT));
        Thread accept = new Thread(() -> {
            while (running) {
                try {
                    Socket socket = server.accept();
                    socket.setTcpNoDelay(true);
                    socket.setSendBufferSize(2 * 1024 * 1024);
                    OutputStream out = socket.getOutputStream();
                    muxer.addClient(out);
                    requestKeyframe();
                    Log.i(TAG, "Client collegato: " + socket.getRemoteSocketAddress());
                } catch (Throwable t) {
                    if (running) Log.w(TAG, "Accept fallita", t);
                }
            }
        }, "keephz-accept");
        accept.setDaemon(true);
        accept.start();
    }

    private void startVideo() throws Exception {
        MediaFormat format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_HEVC, WIDTH, HEIGHT);
        format.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        format.setInteger(MediaFormat.KEY_BIT_RATE, VIDEO_BITRATE);
        format.setInteger(MediaFormat.KEY_BITRATE_MODE, MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR);
        format.setInteger(MediaFormat.KEY_FRAME_RATE, FPS);
        // L'engine shell NON usava IDRe periodiche: intra-refresh + i-frame-interval -1.
        // IDR complete ogni secondo a 10 Mbps affamano il CBR e producono gli scatti.
        try { format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, -1); }
        catch (Throwable t) { format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 5); }
        try { format.setInteger(MediaFormat.KEY_INTRA_REFRESH_PERIOD, FPS); } catch (Throwable ignored) {}
        try { format.setInteger("vendor.qti-ext-enc-intra-refresh.period", FPS); } catch (Throwable ignored) {}
        try { format.setInteger("vendor.qti-ext-enc-intra-refresh.mode", 1); } catch (Throwable ignored) {}
        try { format.setFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER, FPS); } catch (Throwable ignored) {}
        try { format.setLong("repeat-previous-frame-after", 50_000L); } catch (Throwable ignored) {}
        setOptional(format, "capture-rate", FPS);
        setOptional(format, "operating-rate", FPS);
        setOptional(format, "max-bframes", 0);
        setOptional(format, "prepend-sps-pps-to-idr-frames", 1);
        setOptional(format, "priority", 0);
        setOptional(format, "low-latency", 1);
        setOptional(format, "vendor.qti-ext-enc-low-latency.enable", 1);

        try { videoCodec = MediaCodec.createByCodecName("c2.qti.hevc.encoder"); }
        catch (Throwable ignored) { videoCodec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_HEVC); }
        videoCodec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
        inputSurface = videoCodec.createInputSurface();
        videoCodec.start();
        virtualDisplay = projection.createVirtualDisplay(
                "KeepHzWireless", WIDTH, HEIGHT, 400,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                inputSurface, null, null);

        Thread drain = new Thread(this::drainVideo, "keephz-video");
        drain.setDaemon(true);
        drain.start();
    }

    private void drainVideo() {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        while (running) {
            try {
                int index = videoCodec.dequeueOutputBuffer(info, 10_000);
                if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat out = videoCodec.getOutputFormat();
                    ByteBuffer vps = out.getByteBuffer("csd-0");
                    if (vps != null) {
                        codecConfig = new byte[vps.remaining()];
                        vps.get(codecConfig);
                    }
                    continue;
                }
                if (index < 0) continue;
                ByteBuffer buffer = videoCodec.getOutputBuffer(index);
                if (buffer != null && info.size > 0) {
                    buffer.position(info.offset);
                    buffer.limit(info.offset + info.size);
                    byte[] data = new byte[info.size];
                    buffer.get(data);
                    if ((info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0) {
                        codecConfig = data;
                    } else {
                        if ((info.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME) != 0 && codecConfig != null) {
                            muxer.writeVideo(codecConfig, 0, codecConfig.length, info.presentationTimeUs);
                        }
                        muxer.writeVideo(data, 0, data.length, info.presentationTimeUs);
                    }
                }
                videoCodec.releaseOutputBuffer(index, false);
            } catch (Throwable t) {
                if (running) Log.e(TAG, "Video drain fallito", t);
                break;
            }
        }
    }

    private void startAudio() throws Exception {
        MediaFormat aac = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, SAMPLE_RATE, CHANNELS);
        aac.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC);
        aac.setInteger(MediaFormat.KEY_BIT_RATE, 128_000);
        aac.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16_384);
        audioCodec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC);
        audioCodec.configure(aac, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
        audioCodec.start();

        try {
            AudioPlaybackCaptureConfiguration capture = new AudioPlaybackCaptureConfiguration.Builder(projection)
                    .addMatchingUsage(AudioAttributes.USAGE_GAME)
                    .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                    .build();
            AudioFormat pcm = new AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(SAMPLE_RATE)
                    .setChannelMask(AudioFormat.CHANNEL_IN_STEREO)
                    .build();
            int min = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_STEREO, AudioFormat.ENCODING_PCM_16BIT);
            audioRecord = new AudioRecord.Builder()
                    .setAudioPlaybackCaptureConfig(capture)
                    .setAudioFormat(pcm)
                    .setBufferSizeInBytes(Math.max(min * 4, 32_768))
                    .build();
            audioRecord.startRecording();
            if (audioRecord.getState() != AudioRecord.STATE_INITIALIZED
                    || audioRecord.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) {
                audioRecord.release();
                audioRecord = null;
                Log.w(TAG, "Playback capture non inizializzata; genero silenzio AAC");
            }
        } catch (Throwable t) {
            audioRecord = null;
            Log.w(TAG, "Audio playback non disponibile; genero silenzio AAC", t);
        }

        Thread audio = new Thread(this::audioLoop, "keephz-audio");
        audio.setDaemon(true);
        audio.start();
    }

    private void audioLoop() {
        byte[] pcm = new byte[3840]; // 20 ms, stereo PCM16 @ 48 kHz
        long firstPtsUs = System.nanoTime() / 1000L;
        long frames = 0;
        int readErrors = 0;
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        while (running) {
            try {
                int size = 0;
                if (audioRecord != null) {
                    size = audioRecord.read(pcm, 0, pcm.length, AudioRecord.READ_BLOCKING);
                    if (size <= 0) {
                        if (++readErrors > 50) {
                            Log.w(TAG, "Playback capture muto: passo al silenzio AAC");
                            try { audioRecord.release(); } catch (Throwable ignored) {}
                            audioRecord = null;
                        } else {
                            continue;
                        }
                    } else {
                        readErrors = 0;
                    }
                }
                if (audioRecord == null) {
                    Arrays.fill(pcm, (byte) 0);
                    size = pcm.length;
                    try { Thread.sleep(20); } catch (InterruptedException ignored) { break; }
                }
                long pts = firstPtsUs + (frames * 1_000_000L) / SAMPLE_RATE;
                frames += size / (CHANNELS * 2);
                int input = audioCodec.dequeueInputBuffer(10_000);
                if (input >= 0) {
                    ByteBuffer in = audioCodec.getInputBuffer(input);
                    in.clear();
                    in.put(pcm, 0, size);
                    audioCodec.queueInputBuffer(input, 0, size, pts, 0);
                }
                int output = audioCodec.dequeueOutputBuffer(info, 0);
                while (output >= 0) {
                    ByteBuffer out = audioCodec.getOutputBuffer(output);
                    if (out != null && info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                        out.position(info.offset);
                        out.limit(info.offset + info.size);
                        // Stessa busta ADTS dell'engine shell: ffmpeg sonda l'AAC-in-TS solo con header adatti.
                        int adtsLength = info.size + 7;
                        byte[] adts = new byte[adtsLength];
                        adts[0] = (byte) 0xff;
                        adts[1] = (byte) 0xf1;
                        adts[2] = (byte) 0x4c; // AAC-LC, 48 kHz, stereo
                        adts[3] = (byte) (0x80 | (adtsLength >> 11));
                        adts[4] = (byte) ((adtsLength & 0x7ff) >> 3);
                        adts[5] = (byte) (((adtsLength & 7) << 5) | 0x1f);
                        adts[6] = (byte) 0xfc;
                        out.get(adts, 7, info.size);
                        muxer.writeAudio(adts, 0, adts.length, info.presentationTimeUs);
                    }
                    audioCodec.releaseOutputBuffer(output, false);
                    output = audioCodec.dequeueOutputBuffer(info, 0);
                }
            } catch (Throwable t) {
                if (running) Log.e(TAG, "Audio loop fallito", t);
                break;
            }
        }
    }

    private static void setOptional(MediaFormat format, String key, int value) {
        try { format.setInteger(key, value); } catch (Throwable ignored) {}
    }

    private void requestKeyframe() {
        try {
            Bundle params = new Bundle();
            params.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0);
            videoCodec.setParameters(params);
        } catch (Throwable ignored) {}
    }

    private synchronized void stopCapture() {
        if (!running && projection == null) return;
        running = false;
        try { if (server != null) server.close(); } catch (Throwable ignored) {}
        try { if (muxer != null) muxer.close(); } catch (Throwable ignored) {}
        try { if (audioRecord != null) { audioRecord.stop(); audioRecord.release(); } } catch (Throwable ignored) {}
        try { if (audioCodec != null) { audioCodec.stop(); audioCodec.release(); } } catch (Throwable ignored) {}
        try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Throwable ignored) {}
        try { if (videoCodec != null) { videoCodec.stop(); videoCodec.release(); } } catch (Throwable ignored) {}
        try { if (inputSurface != null) inputSurface.release(); } catch (Throwable ignored) {}
        MediaProjection p = projection;
        projection = null;
        try { if (p != null) p.stop(); } catch (Throwable ignored) {}
        server = null; muxer = null; audioRecord = null; audioCodec = null;
        virtualDisplay = null; videoCodec = null; inputSurface = null;
        stopForeground(STOP_FOREGROUND_REMOVE);
    }

    @Override public void onDestroy() { stopCapture(); super.onDestroy(); }
}
