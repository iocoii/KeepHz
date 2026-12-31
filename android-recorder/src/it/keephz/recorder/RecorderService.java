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
import android.media.audiofx.AcousticEchoCanceler;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.*;
import android.provider.MediaStore;
import android.system.Os;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.Surface;
import android.widget.RemoteViews;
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
 * Records the screen, the game audio and, if asked, the voice to MP4 segments.
 *
 * Two rules. The virtual display is named EncodeVirtualTest: MagicOS then leaves the panel at its
 * high refresh rate (docs: results/devices/2026-12-25_frame-id.md). And "recording" is only ever
 * reported while the file on disk is really growing with new video frames.
 */
public class RecorderService extends Service {
    static final String START = "start", STOP = "stop", CLIP = "clip";
    private static final String TAG = "KeepHz", CHANNEL = "rec", CLIPS = "clips", ALERT = "alert";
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
    private AudioRecord playback, voice;
    private final byte[] voiceQueue = new byte[48000]; // half a second of 16-bit mono
    private int voiceQueued;
    private AcousticEchoCanceler echo;
    private boolean voiceReady;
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

    // "Only the best moments": nothing goes to disk until the notification button asks for a clip.
    private int clipSeconds;
    private ClipBuffer clips;
    private SharedMemory clipMemory;
    private ByteBuffer clipBytes;
    private Thread clipThread;
    private volatile String clipNote = "";
    private String shown = "";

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
             .put("clip_seconds", s.clipSeconds).put("clips", s.clipSeconds > 0 ? s.segment : 0)
             .put("audio", s.withAudio).put("silent", s.withAudio && s.silentSinceMs > 0 && SystemClock.elapsedRealtime() - s.silentSinceMs > 15000);
        }
        return o;
    }

    static boolean isRecording() { return live != null; }
    static String error() { return lastError; }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        if (i == null || STOP.equals(i.getAction())) { finish(""); return START_NOT_STICKY; }
        if (CLIP.equals(i.getAction())) {
            if (live == null) stopSelf(); else saveClip();
            return START_NOT_STICKY;
        }
        if (live != null) return START_NOT_STICKY;
        main = new Handler(Looper.getMainLooper());
        clipSeconds = i.getIntExtra("clip", 0);
        channels();
        // 32 is FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION, 128 is MICROPHONE, which exists from Android 11.
        startForeground(1, status("Starting…"), 32 | (i.getBooleanExtra("voice", false) && Build.VERSION.SDK_INT >= 30 ? 128 : 0));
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
        boolean withPlayback = i.getBooleanExtra("audio", true), withVoice = i.getBooleanExtra("voice", false);
        withAudio = withPlayback || withVoice;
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
        if (clipSeconds > 0) {
            // Room for the clip, plus a keyframe interval and the peaks of the encoder. Outside the app's own small heap.
            long room = (i.getIntExtra("bitrate", 10_000_000) + 192_000L) / 8 * (clipSeconds + 3) * 5 / 4;
            clipMemory = SharedMemory.create("keephz-clip", (int) Math.min(room, 400_000_000L));
            clipBytes = clipMemory.mapReadWrite();
            clips = new ClipBuffer(clipBytes);
        }
        running = true;
        Monitor.log((clipSeconds > 0 ? "Keeping the last " + clipSeconds + " s, " : "Recording ") + resolution + " at " + targetFps + " FPS");
        startVideo(w, h, m.densityDpi, i.getIntExtra("bitrate", 10_000_000));
        if (withAudio) startAudio(withPlayback, withVoice);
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
    private void startAudio(boolean withPlayback, boolean withVoice) throws Exception {
        if (withPlayback) playback = openPlayback();
        if (withVoice) voice = openVoice();
        MediaFormat f = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, 48000, 2);
        f.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC);
        f.setInteger(MediaFormat.KEY_BIT_RATE, 192_000);
        f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16384);
        audioCodec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC);
        audioCodec.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
        audioCodec.start();
        if (playback != null) playback.startRecording();
        if (voice != null) voice.startRecording();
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

    @SuppressWarnings("MissingPermission")
    private AudioRecord openPlayback() {
        AudioFormat af = new AudioFormat.Builder().setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_IN_STEREO)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build();
        AudioPlaybackCaptureConfiguration.Builder capture = new AudioPlaybackCaptureConfiguration.Builder(projection);
        if (uid >= 0) capture.addMatchingUid(uid);
        else capture.addMatchingUsage(AudioAttributes.USAGE_GAME).addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN);
        return new AudioRecord.Builder().setAudioFormat(af).setBufferSizeInBytes(48000)
                .setAudioPlaybackCaptureConfig(capture.build()).build();
    }

    /**
     * Without headphones the microphone also hears the game from the speakers. The source made for calls removes what the
     * device itself is playing. With headphones there is nothing to remove, and the plain microphone sounds better.
     */
    @SuppressWarnings("MissingPermission")
    private AudioRecord openVoice() {
        boolean headphones = false;
        for (AudioDeviceInfo d : getSystemService(AudioManager.class).getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
            int t = d.getType();
            headphones |= t == AudioDeviceInfo.TYPE_WIRED_HEADPHONES || t == AudioDeviceInfo.TYPE_WIRED_HEADSET || t == AudioDeviceInfo.TYPE_USB_HEADSET
                    || t == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || t == 26 /* TYPE_BLE_HEADSET, Android 12 */;
        }
        AudioRecord r = new AudioRecord.Builder()
                .setAudioSource(headphones ? MediaRecorder.AudioSource.MIC : MediaRecorder.AudioSource.VOICE_COMMUNICATION)
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                .setBufferSizeInBytes(48000).build();
        if (!headphones && AcousticEchoCanceler.isAvailable()) {
            echo = AcousticEchoCanceler.create(r.getAudioSessionId());
            if (echo != null) echo.setEnabled(true);
        }
        Monitor.log("Voice: " + (headphones ? "headphones" : echo != null && echo.getEnabled() ? "speakers, echo removed" : "speakers, this device has no echo filter"));
        return r;
    }

    /**
     * Adds the microphone to a block of what the device plays. The two sources do not deliver at the same instant, so the
     * voice waits in a short queue: 40 ms to start, and what goes past 200 ms is dropped to stay in step with the picture.
     */
    private void addVoice(byte[] pcm, int n) {
        int got = voice.read(voiceQueue, voiceQueued, voiceQueue.length - voiceQueued, AudioRecord.READ_NON_BLOCKING);
        if (got > 0) voiceQueued += got;
        final int ms = 96;
        if (voiceQueued > 200 * ms) dropVoice(voiceQueued - 40 * ms);
        if (voiceQueued >= 40 * ms) voiceReady = true;
        if (!voiceReady) return;
        int use = Math.min(n / 2, voiceQueued) & ~1;
        for (int k = 0; k < use; k += 2) {
            int v = sample(voiceQueue, k);
            put(pcm, 2 * k, sample(pcm, 2 * k) + v);
            put(pcm, 2 * k + 2, sample(pcm, 2 * k + 2) + v);
        }
        dropVoice(use);
        if (use < n / 2) voiceReady = false;
    }

    private void dropVoice(int bytes) {
        voiceQueued -= bytes;
        System.arraycopy(voiceQueue, bytes, voiceQueue, 0, voiceQueued);
    }

    private static int sample(byte[] b, int k) { return (short) ((b[k] & 255) | (b[k + 1] << 8)); }

    private static void put(byte[] b, int k, int v) {
        v = Math.max(-32768, Math.min(32767, v));
        b[k] = (byte) v;
        b[k + 1] = (byte) (v >> 8);
    }

    /** One block of stereo sound: what the device plays, with the voice on top, or the voice alone. */
    private int readAudio(byte[] pcm, byte[] mono) {
        if (playback == null) {
            int n = voice.read(mono, 0, mono.length);
            for (int k = 0; k + 1 < n; k += 2) {
                int v = sample(mono, k);
                put(pcm, 2 * k, v);
                put(pcm, 2 * k + 2, v);
            }
            return n > 0 ? n / 2 * 4 : n;
        }
        int n = playback.read(pcm, 0, pcm.length);
        if (n <= 0) return n;
        if (gain != 1) for (int k = 0; k + 1 < n; k += 2) put(pcm, k, Math.round(sample(pcm, k) * gain));
        if (voice != null) addVoice(pcm, n);
        return n;
    }

    private void recordAudio() {
            byte[] pcm = new byte[4096], mono = new byte[2048];
            long nextUs = 0;
            while (running) {
                int n = readAudio(pcm, mono);
                if (n <= 0) continue;
                int peak = 0;
                for (int k = 0; k + 1 < n; k += 2) peak = Math.max(peak, Math.abs(sample(pcm, k)));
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
        if (clips != null) {
            data.limit(info.offset + info.size).position(info.offset);
            clips.add(data, info.size, info.presentationTimeUs, info.flags, isVideo, key);
            if (isVideo) { totalFrames++; lastVideoUs = info.presentationTimeUs; }
            else lastAudioUs = info.presentationTimeUs;
            return;
        }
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

    /** Writes what is in memory to a new file, while the recording goes on. */
    private void saveClip() {
        if (clips == null || !running || clipThread != null && clipThread.isAlive()) return;
        clipThread = new Thread(() -> {
            Uri to = null;
            boolean good = false;
            String clip = "";
            try {
                MediaFormat v, a;
                synchronized (this) { v = videoFormat; a = audioFormat; }
                List<ClipBuffer.Sample> samples = clips.last(clipSeconds * 1_000_000L);
                if (samples.isEmpty()) { clipNote = "Nothing to save yet"; return; }
                clip = "keephz_clip_" + new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.ROOT).format(new Date()) + "_" + targetFps + "fps.mp4";
                ContentValues c = new ContentValues();
                c.put(MediaStore.Video.Media.DISPLAY_NAME, clip);
                c.put(MediaStore.Video.Media.MIME_TYPE, "video/mp4");
                c.put(MediaStore.Video.Media.RELATIVE_PATH, "Movies/KeepHz");
                c.put(MediaStore.Video.Media.IS_PENDING, 1);
                to = getContentResolver().insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, c);
                try (ParcelFileDescriptor f = getContentResolver().openFileDescriptor(to, "rw")) {
                    MediaMuxer m = new MediaMuxer(f.getFileDescriptor(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
                    try {
                        int vt = m.addTrack(v), at = withAudio ? m.addTrack(a) : -1;
                        m.start();
                        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
                        for (ClipBuffer.Sample s : samples) {
                            info.set(0, s.size, s.timeUs, s.flags);
                            m.writeSampleData(s.video ? vt : at, clips.read(s), info);
                            clips.saved(s);
                        }
                        clips.done();
                        m.stop();
                    } finally { m.release(); }
                    long written = Os.fstat(f.getFileDescriptor()).st_size;
                    synchronized (this) { closedBytes += written; segment++; }
                }
                ContentValues ready = new ContentValues();
                ready.put(MediaStore.Video.Media.IS_PENDING, 0);
                getContentResolver().update(to, ready, null, null);
                good = true;
                lastSaved = clip;
                clipNote = "Saved. Still recording";
                Monitor.log("Saved " + clip);
                buzz(new long[]{0, 60, 80, 60});
            } catch (Exception e) {
                Log.e(TAG, "clip not saved", e);
                clipNote = "Clip NOT saved";
                Monitor.log("Clip not saved: " + e.getMessage());
                buzz(new long[]{0, 400, 150, 400});
            } finally {
                clips.done();
                if (!good && to != null) getContentResolver().delete(to, null, null);
                String note = clipNote;
                main.postDelayed(() -> { if (note.equals(clipNote)) clipNote = ""; }, 4000);
            }
        }, "keephz-clip");
        clipThread.start();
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
            if (size > lastSize || clips != null && frames > lastFrames) lastGrowthMs = now;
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
            // On a still screen encoders space keyframes out, and a clip can only start on one.
            if (clips != null) requestKeyframe();
            String text = "ok".equals(health) && clips != null
                    ? (clipNote.isEmpty() ? (segment == 0 ? "Keeping the last " + clipSeconds + " s" : segment + " saved · still recording") : clipNote)
                    : "ok".equals(health)
                    ? String.format(Locale.US, "Recording · %d fps · %.0f MB", fpsNow, (closedBytes + size) / 1e6)
                    : "stalled".equals(health) ? "WARNING: nothing is being written" : "Checking that it writes…";
            // Left alone when nothing changed: redrawing it every second could swallow a tap on its button.
            if (clips == null || !text.equals(shown)) n.notify(1, status(text));
            shown = text;
            main.postDelayed(this, 1000);
        }
    };

    private void finish(String error) {
        boolean was = running;
        running = false;
        if (main != null) main.removeCallbacks(watch);
        // Stopping the source first wakes the audio thread up: nothing may still use a codec when it is released below.
        try { if (playback != null) playback.stop(); } catch (Exception ignored) { }
        try { if (voice != null) voice.stop(); } catch (Exception ignored) { }
        join(videoThread); join(audioThread); join(clipThread);
        int parts; long bytes, frames;
        synchronized (this) {
            closeSegment();
            parts = segment; bytes = closedBytes; frames = totalFrames;
        }
        try { if (display != null) display.release(); } catch (Exception ignored) { }
        try { if (projection != null) projection.stop(); } catch (Exception ignored) { }
        try { if (video != null) { video.stop(); video.release(); } } catch (Exception ignored) { }
        try { if (playback != null) playback.release(); } catch (Exception ignored) { }
        try { if (echo != null) echo.release(); } catch (Exception ignored) { }
        try { if (voice != null) voice.release(); } catch (Exception ignored) { }
        try { if (audioCodec != null) { audioCodec.stop(); audioCodec.release(); } } catch (Exception ignored) { }
        if (surface != null) surface.release();
        if (clipMemory != null && (clipThread == null || !clipThread.isAlive())) {
            clips = null;
            SharedMemory.unmap(clipBytes);
            clipMemory.close();
        }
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
        // Above the silent notifications, so the button is easy to reach, but without a sound.
        NotificationChannel clip = new NotificationChannel(CLIPS, "Save clip button", NotificationManager.IMPORTANCE_DEFAULT);
        clip.setSound(null, null);
        n.createNotificationChannel(clip);
        n.createNotificationChannel(al);
    }

    private Notification status(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, RecorderService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent clip = PendingIntent.getService(this, 2, new Intent(this, RecorderService.class).setAction(CLIP), PendingIntent.FLAG_IMMUTABLE);
        if (clipSeconds > 0) {
            RemoteViews view = new RemoteViews(getPackageName(), R.layout.clip);
            view.setTextViewText(R.id.note, text);
            view.setOnClickPendingIntent(R.id.save, clip);
            view.setOnClickPendingIntent(R.id.finish, stop);
            // A tap anywhere else saves too: opening KeepHz would take the player out of the game.
            return new Notification.Builder(this, CLIPS).setSmallIcon(R.drawable.icon).setContentTitle("KeepHz").setContentText(text)
                    .setStyle(new Notification.DecoratedCustomViewStyle()).setCustomContentView(view).setCustomBigContentView(view)
                    .setOngoing(true).setOnlyAlertOnce(true).setContentIntent(clip).build();
        }
        Notification.Builder n = new Notification.Builder(this, CHANNEL).setSmallIcon(R.drawable.icon).setContentTitle("KeepHz")
                .setContentText(text).setOngoing(true).setOnlyAlertOnce(true).setContentIntent(open);
        return n.addAction(new Notification.Action.Builder(null, "Finish", stop).build()).build();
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
