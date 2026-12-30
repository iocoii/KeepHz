package it.keephz.recorder;

import android.app.*;
import android.content.ContentResolver;
import android.content.ContentUris;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.*;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.*;
import android.provider.MediaStore;
import android.system.Os;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.Surface;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.nio.ByteBuffer;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Records the screen and the game audio to MP4 segments.
 *
 * Two rules. The virtual display is named EncodeVirtualTest: MagicOS then leaves the panel at its
 * high refresh rate (docs: results/devices/2026-12-25_frame-id.md). And "recording" is only ever
 * reported while the file on disk is really growing with new video frames.
 */
public class RecorderService extends Service {
    static final String START = "start", STOP = "stop";
    private static final String TAG = "KeepHz", CHANNEL = "rec", ALERT = "alert";
        private static volatile RecorderService live;
    private static volatile String lastSaved, lastError = "";

    private long segmentUs, lastVideoUs, lastAudioUs;
    private volatile int lostAudio;
    private volatile String name = "";
    private volatile double mbps, audioLagMs;
    private float gain = 1;
    private int uid = -1;

    private MediaProjection projection;
    private VirtualDisplay display;
    private MediaCodec video, audioCodec;
    private Surface surface;
    private AudioRecord mic;
    private Thread videoThread, audioThread;
    private volatile boolean running;
    private boolean withAudio = true;
    private String videoType = MediaFormat.MIMETYPE_VIDEO_HEVC;
    private Handler main;

    // muxer state, guarded by "this"
    private MediaMuxer muxer;
    private ParcelFileDescriptor file;
    private Uri uri;
    private MediaFormat videoFormat, audioFormat;
    private int videoTrack, audioTrack, segment;
    private long segmentStartUs, segmentFrames, closedBytes, totalFrames;
    private String session;

    private volatile int audioPeak;
    private long startedMs, lastFrames, lastSize, lastGrowthMs, lastFrameMs, silentSinceMs;
    private volatile String health = "starting", resolution = "";
    private volatile int fpsNow, targetFps;
    private boolean confirmed;

    @Override public IBinder onBind(Intent i) { return null; }

    /** Live facts about the recording, merged into the monitor's state. */
    static JSONObject snapshot() throws Exception {
        RecorderService s = live;
        JSONObject o = new JSONObject().put("active", s != null);
        if (lastSaved != null) o.put("last_saved", new JSONObject().put("name", lastSaved));
        if (s == null) return o;
        synchronized (s) {
            o.put("health", s.health).put("elapsed_s", (SystemClock.elapsedRealtime() - s.startedMs) / 1000.0)
             .put("size_bytes", s.closedBytes + s.size()).put("fps", s.fpsNow).put("mbps", s.mbps)
             .put("file", s.name).put("resolution", s.resolution).put("audio_lag_ms", s.audioLagMs)
             .put("level", s.audioPeak * 100 / 32767)
             .put("audio", s.withAudio).put("silent", s.withAudio && s.silentSinceMs > 0 && SystemClock.elapsedRealtime() - s.silentSinceMs > 15000);
        }
        return o;
    }

    static boolean isRecording() { return live != null; }
    static String error() { return lastError; }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        if (i == null || STOP.equals(i.getAction())) { finish(""); return START_NOT_STICKY; }
        if (live != null) return START_NOT_STICKY;
        main = new Handler(Looper.getMainLooper());
        channels();
        startForeground(1, status("Starting…"), 32 /* FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION */);
        live = this;
        lastError = "";
        Monitor.get(this).sessionStart();
        try {
            begin(i);
        } catch (Exception e) {
            Log.e(TAG, "start failed", e);
            finish("Could not start recording: " + e.getMessage());
        }
        return START_NOT_STICKY;
    }

    private void begin(Intent i) throws Exception {
        Intent data = i.getParcelableExtra("data");
        projection = getSystemService(MediaProjectionManager.class).getMediaProjection(i.getIntExtra("result", 0), data);
        projection.registerCallback(new MediaProjection.Callback() {
            @Override public void onStop() { if (running) finish("Android ended the screen capture"); }
        }, main);

        targetFps = i.getIntExtra("fps", 60);
        gain = (float) Math.pow(10, i.getDoubleExtra("gain", 0) / 20);
        uid = i.getIntExtra("uid", -1);
        withAudio = i.getBooleanExtra("audio", true);
        if ("avc".equals(i.getStringExtra("codec"))) videoType = MediaFormat.MIMETYPE_VIDEO_AVC;
        segmentUs = i.getIntExtra("split", 0) * 60_000_000L;
        DisplayMetrics m = new DisplayMetrics();
        getSystemService(DisplayManager.class).getDisplay(0).getRealMetrics(m);
        int longSide = Math.max(m.widthPixels, m.heightPixels), shortSide = Math.min(m.widthPixels, m.heightPixels);
        int wanted = i.getIntExtra("height", 1080);
        int h = Math.min(wanted == 0 ? shortSide : wanted, shortSide) / 16 * 16;
        int w = Math.round(h * (float) longSide / shortSide / 16f) * 16;
        resolution = w + "×" + h;

        session = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.ROOT).format(new Date());
        running = true;
        Monitor.log("Recording " + resolution + " at " + targetFps + " FPS");
        startVideo(w, h, m.densityDpi, i.getIntExtra("bitrate", 10_000_000));
        if (withAudio) startAudio();
        startedMs = lastGrowthMs = lastFrameMs = SystemClock.elapsedRealtime();
        main.postDelayed(watch, 1000);
    }

    private void startVideo(int w, int h, int dpi, int bitrate) throws Exception {
        MediaFormat f = MediaFormat.createVideoFormat(videoType, w, h);
        f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        f.setInteger(MediaFormat.KEY_BIT_RATE, bitrate);
        f.setInteger(MediaFormat.KEY_FRAME_RATE, targetFps);
        f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1);
        // A still screen must keep producing frames, otherwise "no new frames" would be ambiguous.
        f.setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 100_000);
        // Below the panel rate the cap thins the frames out, and a little margin keeps the cadence. At the panel rate there
        // is nothing to thin out: a tight cap only drops frames that arrive early (3 % of them, see results/devices).
        float panel = getSystemService(DisplayManager.class).getDisplay(0).getRefreshRate();
        f.setFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER, targetFps * (targetFps >= panel - 1 ? 1.25f : 1.04f));
        video = MediaCodec.createEncoderByType(videoType);
        video.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
        surface = video.createInputSurface();
        video.start();
        display = projection.createVirtualDisplay("EncodeVirtualTest", w, h, dpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, surface, null, null);
        videoThread = new Thread(() -> drain(video, true), "keephz-video");
        videoThread.start();
    }

    @SuppressWarnings("MissingPermission")
    private void startAudio() throws Exception {
        AudioFormat af = new AudioFormat.Builder().setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_IN_STEREO)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build();
        AudioPlaybackCaptureConfiguration.Builder capture = new AudioPlaybackCaptureConfiguration.Builder(projection);
        if (uid >= 0) capture.addMatchingUid(uid);
        else capture.addMatchingUsage(AudioAttributes.USAGE_GAME).addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN);
        mic = new AudioRecord.Builder().setAudioFormat(af).setBufferSizeInBytes(48000)
                .setAudioPlaybackCaptureConfig(capture.build()).build();
        MediaFormat f = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, 48000, 2);
        f.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC);
        f.setInteger(MediaFormat.KEY_BIT_RATE, 192_000);
        f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16384);
        audioCodec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC);
        audioCodec.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
        audioCodec.start();
        mic.startRecording();
        silentSinceMs = SystemClock.elapsedRealtime();
        audioThread = new Thread(() -> {
            try { recordAudio(); }
            catch (Exception e) {
                // While closing, the recorder is stopped under this thread on purpose.
                if (!running) return;
                Log.e(TAG, "audio failed", e);
                running = false;
                main.post(() -> finish("Audio error: " + e.getMessage()));
            }
        }, "keephz-audio");
        audioThread.start();
    }

    private void recordAudio() {
            byte[] pcm = new byte[4096];
            long nextUs = 0;
            while (running) {
                int n = mic.read(pcm, 0, pcm.length);
                if (n <= 0) continue;
                int peak = 0;
                for (int k = 0; k + 1 < n; k += 2) {
                    int v = (short) ((pcm[k] & 255) | (pcm[k + 1] << 8));
                    if (gain != 1) {
                        v = Math.max(-32768, Math.min(32767, Math.round(v * gain)));
                        pcm[k] = (byte) v;
                        pcm[k + 1] = (byte) (v >> 8);
                    }
                    peak = Math.max(peak, Math.abs(v));
                }
                audioPeak = peak;
                if (peak > 30) silentSinceMs = 0;
                else if (silentSinceMs == 0) silentSinceMs = SystemClock.elapsedRealtime();
                // Sample-counted clock, re-anchored to the monotonic clock (the one video uses) if it drifts.
                long durationUs = n / 4 * 1_000_000L / 48000, nowUs = System.nanoTime() / 1000 - durationUs;
                if (nextUs == 0 || Math.abs(nowUs - nextUs) > 100_000) nextUs = Math.max(nowUs, nextUs);
                // Under load the encoder can be late: empty its output and try again before giving a block up.
                int in = audioCodec.dequeueInputBuffer(20_000);
                for (int k = 0; in < 0 && running && k < 5; k++) {
                    drainOnce(audioCodec, false, new MediaCodec.BufferInfo(), 0);
                    in = audioCodec.dequeueInputBuffer(20_000);
                }
                if (in < 0) lostAudio++;
                else {
                    ByteBuffer b = audioCodec.getInputBuffer(in);
                    b.clear();
                    b.put(pcm, 0, n);
                    audioCodec.queueInputBuffer(in, 0, n, nextUs, 0);
                }
                nextUs += durationUs;
                drainOnce(audioCodec, false, new MediaCodec.BufferInfo(), 0);
            }
    }

    private void drain(MediaCodec codec, boolean isVideo) {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        while (running) drainOnce(codec, isVideo, info, 20_000);
    }

    private void drainOnce(MediaCodec codec, boolean isVideo, MediaCodec.BufferInfo info, long timeoutUs) {
        try {
            int index = codec.dequeueOutputBuffer(info, timeoutUs);
            if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                synchronized (this) {
                    if (isVideo) videoFormat = codec.getOutputFormat(); else audioFormat = codec.getOutputFormat();
                }
            } else if (index >= 0) {
                ByteBuffer b = codec.getOutputBuffer(index);
                if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) write(isVideo, b, info);
                codec.releaseOutputBuffer(index, false);
            }
        } catch (Exception e) {
            if (running) {
                Log.e(TAG, "codec/muxer failed", e);
                main.post(() -> finish("Recording error: " + e.getMessage()));
                running = false;
            }
        }
    }

    /** A segment always starts on a video keyframe, so every file plays on its own. */
    private synchronized void write(boolean isVideo, ByteBuffer data, MediaCodec.BufferInfo info) throws Exception {
        if (videoFormat == null || (withAudio && audioFormat == null)) return;
        boolean key = isVideo && (info.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME) != 0;
        if (key && (muxer == null || segmentUs > 0 && info.presentationTimeUs - segmentStartUs >= segmentUs)) {
            closeSegment();
            openSegment(info.presentationTimeUs);
        }
        if (muxer == null) {
            if (isVideo) requestKeyframe();
            return;
        }
        if (info.presentationTimeUs < segmentStartUs) return;
        muxer.writeSampleData(isVideo ? videoTrack : audioTrack, data, info);
        if (isVideo) { totalFrames++; segmentFrames++; lastVideoUs = info.presentationTimeUs; }
        else lastAudioUs = info.presentationTimeUs;
    }

    private void requestKeyframe() {
        Bundle b = new Bundle();
        b.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0);
        video.setParameters(b);
    }

    private void openSegment(long startUs) throws Exception {
        segment++;
        ContentValues v = new ContentValues();
        name = "keephz_" + session + "_" + targetFps + "fps" + (segment > 1 ? String.format(Locale.ROOT, "_%03d", segment) : "") + ".mp4";
        v.put(MediaStore.Video.Media.DISPLAY_NAME, name);
        v.put(MediaStore.Video.Media.MIME_TYPE, "video/mp4");
        v.put(MediaStore.Video.Media.RELATIVE_PATH, "Movies/KeepHz");
        v.put(MediaStore.Video.Media.IS_PENDING, 1);
        uri = getContentResolver().insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, v);
        file = getContentResolver().openFileDescriptor(uri, "rw");
        muxer = new MediaMuxer(file.getFileDescriptor(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
        videoTrack = muxer.addTrack(videoFormat);
        if (withAudio) audioTrack = muxer.addTrack(audioFormat);
        muxer.start();
        segmentStartUs = startUs;
        segmentFrames = 0;
        lastSize = 0;
    }

    private void closeSegment() {
        if (muxer == null) return;
        boolean good = segmentFrames > 0;
        try { muxer.stop(); } catch (Exception e) { good = false; Log.e(TAG, "segment not finalised", e); }
        muxer.release();
        muxer = null;
        closedBytes += size();
        try { file.close(); } catch (Exception ignored) { }
        file = null;
        if (good) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.Video.Media.IS_PENDING, 0);
            getContentResolver().update(uri, v, null, null);
            lastSaved = name;
            Monitor.log("Saved " + name);
        } else {
            getContentResolver().delete(uri, null, null);
        }
    }

    /** Free space where the videos go, which on some devices is not the partition of the app. */
    static long freeSpace(Context c) {
        File shared = c.getExternalFilesDir(null);
        long free = shared == null ? 0 : shared.getUsableSpace();
        return free > 0 ? free : c.getFilesDir().getUsableSpace();
    }

    /**
     * If Android kills the app while it records, the MP4 has no index and no player opens it, but the file stays there,
     * hidden and still taking space. Only this app's unfinished files in Movies/KeepHz are touched, never while recording.
     */
    static void clearUnfinished(Context c) {
        if (live != null) return;
        Uri all = MediaStore.Video.Media.EXTERNAL_CONTENT_URI;
        String where = MediaStore.Video.Media.IS_PENDING + "=1 AND " + MediaStore.Video.Media.RELATIVE_PATH + "=? AND "
                + MediaStore.Video.Media.OWNER_PACKAGE_NAME + "=?";
        String[] mine = {"Movies/KeepHz/", c.getPackageName()};
        List<Uri> found = new ArrayList<>();
        try {
            Cursor q;
            String[] id = {MediaStore.Video.Media._ID};
            if (Build.VERSION.SDK_INT >= 30) {
                Bundle b = new Bundle();
                b.putString(ContentResolver.QUERY_ARG_SQL_SELECTION, where);
                b.putStringArray(ContentResolver.QUERY_ARG_SQL_SELECTION_ARGS, mine);
                b.putInt(MediaStore.QUERY_ARG_MATCH_PENDING, MediaStore.MATCH_INCLUDE);
                q = c.getContentResolver().query(all, id, b, null);
            } else q = c.getContentResolver().query(MediaStore.setIncludePending(all), id, where, mine, null);
            if (q == null) return;
            try (Cursor rows = q) { while (rows.moveToNext()) found.add(ContentUris.withAppendedId(all, rows.getLong(0))); }
            for (Uri u : found) if (live == null) c.getContentResolver().delete(u, null, null);
        } catch (Exception e) { Log.w(TAG, "unfinished files not checked", e); return; }
        if (!found.isEmpty()) Monitor.log("Android closed KeepHz during a recording: " + found.size() + " unfinished file(s) could not be saved");
    }

    private synchronized long size() {
        if (file == null) return 0;
        try { return Os.fstat(file.getFileDescriptor()).st_size; } catch (Exception e) { return 0; }
    }

    /** Once a second: is the file really growing with new frames? */
    private final Runnable watch = new Runnable() {
        private long lastTick = SystemClock.elapsedRealtime();
        @Override public void run() {
            if (!running) return;
            long now = SystemClock.elapsedRealtime(), size = size(), frames;
            synchronized (RecorderService.this) { frames = totalFrames; }
            fpsNow = (int) Math.round((frames - lastFrames) * 1000.0 / Math.max(1, now - lastTick));
            mbps = Math.max(0, size - lastSize) * 8 / 1000.0 / Math.max(1, now - lastTick);
            synchronized (RecorderService.this) { audioLagMs = lastAudioUs > 0 ? Math.max(0, (lastVideoUs - lastAudioUs) / 1000.0) : 0; }
            if (frames > lastFrames) lastFrameMs = now;
            if (size > lastSize) lastGrowthMs = now;
            lastFrames = frames; lastSize = size; lastTick = now;

            String was = health;
            if (freeSpace(RecorderService.this) < 500L * 1024 * 1024) {
                finish("Storage almost full: the recording was closed");
                return;
            }
            boolean alive = frames > 0 && now - lastFrameMs < 3000 && now - lastGrowthMs < 6000;
            health = alive ? "ok" : (now - startedMs < 6000 ? "starting" : "stalled");
            if ("ok".equals(health) && !confirmed && now - startedMs > 3000) { confirmed = true; buzz(new long[]{0, 60, 80, 60}); }
            NotificationManager n = getSystemService(NotificationManager.class);
            if ("stalled".equals(health) && !"stalled".equals(was)) {
                alert("NOT recording", "The file stopped growing. Open KeepHz.");
                Monitor.log("Problem: the file stopped growing");
            }
            if ("ok".equals(health) && "stalled".equals(was)) n.cancel(2);
            n.notify(1, status("ok".equals(health)
                    ? String.format(Locale.US, "Recording · %d fps · %.0f MB", fpsNow, (closedBytes + size) / 1e6)
                    : "stalled".equals(health) ? "WARNING: nothing is being written" : "Checking that it writes…"));
            main.postDelayed(this, 1000);
        }
    };

    private void finish(String error) {
        boolean was = running;
        running = false;
        if (main != null) main.removeCallbacks(watch);
        // Stopping the source first wakes the audio thread up: nothing may still use a codec when it is released below.
        try { if (mic != null) mic.stop(); } catch (Exception ignored) { }
        join(videoThread); join(audioThread);
        int parts; long bytes, frames;
        synchronized (this) {
            closeSegment();
            parts = segment; bytes = closedBytes; frames = totalFrames;
        }
        try { if (display != null) display.release(); } catch (Exception ignored) { }
        try { if (projection != null) projection.stop(); } catch (Exception ignored) { }
        try { if (video != null) { video.stop(); video.release(); } } catch (Exception ignored) { }
        try { if (mic != null) mic.release(); } catch (Exception ignored) { }
        try { if (audioCodec != null) { audioCodec.stop(); audioCodec.release(); } } catch (Exception ignored) { }
        if (surface != null) surface.release();
        if (was && frames == 0 && error.isEmpty()) error = "Nothing was saved";
        if (lostAudio > 0) Monitor.log("Audio: " + lostAudio + " short gap(s), the device was too busy");
        if (was) Monitor.log(String.format(Locale.US, "Recording finished: %d file(s), %.0f MB", parts, bytes / 1e6));
        if (!error.isEmpty()) { lastError = error; Monitor.log(error); alert("Recording stopped", error); }
        Monitor.get(this).sessionEnd();
        live = null;
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

    private static void join(Thread t) {
        if (t == null || t == Thread.currentThread()) return;
        try { t.join(1500); } catch (InterruptedException ignored) { }
    }

    @Override public void onDestroy() {
        if (running) finish("Android closed the app");
        super.onDestroy();
    }

    private void channels() {
        NotificationManager n = getSystemService(NotificationManager.class);
        NotificationChannel rec = new NotificationChannel(CHANNEL, "Recording", NotificationManager.IMPORTANCE_LOW);
        NotificationChannel al = new NotificationChannel(ALERT, "Recording problems", NotificationManager.IMPORTANCE_HIGH);
        al.enableVibration(true);
        n.createNotificationChannel(rec);
        n.createNotificationChannel(al);
    }

    private Notification status(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, RecorderService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, CHANNEL).setSmallIcon(R.drawable.icon).setContentTitle("KeepHz")
                .setContentText(text).setOngoing(true).setOnlyAlertOnce(true).setContentIntent(open)
                .addAction(new Notification.Action.Builder(null, "Finish", stop).build()).build();
    }

    private void alert(String title, String text) {
        buzz(new long[]{0, 400, 150, 400, 150, 400});
        getSystemService(NotificationManager.class).notify(2, new Notification.Builder(this, ALERT)
                .setSmallIcon(R.drawable.icon).setContentTitle(title).setContentText(text)
                .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE))
                .build());
    }

    private void buzz(long[] pattern) {
        Vibrator v = getSystemService(Vibrator.class);
        if (v != null && v.hasVibrator()) v.vibrate(VibrationEffect.createWaveform(pattern, -1));
    }
}
