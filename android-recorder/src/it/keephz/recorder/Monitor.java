package it.keephz.recorder;

import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.hardware.display.DisplayManager;
import android.net.Uri;
import android.os.*;
import android.provider.MediaStore;
import android.provider.Settings;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** One reading per second: the panel, the battery, the recording, and the figures of the session. */
final class Monitor implements Runnable {
    static final double CRITICAL_BATTERY_C = 46, WARNING_BATTERY_C = 43;
    static final int HOLD_S = 20;
    private static final String[] THERMAL = {"None", "Light", "Moderate", "Severe", "Critical", "Emergency", "Shutdown"};
    private static final ArrayDeque<String> LOG = new ArrayDeque<>();
    private static Monitor instance;

    private final Context c;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayDeque<JSONObject> history = new ArrayDeque<>();
    private final List<JSONObject> rows = new ArrayList<>();
    private JSONObject sample = new JSONObject();
    private long sessionStartedMs, lastTickMs, criticalSinceMs;
    private double duration, high, observed, peak = Double.NaN;
    private boolean sessionActive;
    private int lowSetting = -1;
    private double lowest;

    static synchronized Monitor get(Context c) {
        if (instance == null) {
            instance = new Monitor(c.getApplicationContext());
            instance.main.post(instance);
        }
        return instance;
    }

    private Monitor(Context c) { this.c = c; }

    static synchronized void log(String line) {
        LOG.add(new SimpleDateFormat("HH:mm:ss", Locale.ROOT).format(new Date()) + "  " + line);
        while (LOG.size() > 200) LOG.removeFirst();
    }

    boolean autoStop() { return c.getSharedPreferences("keephz", 0).getBoolean("auto_stop", false); }

    void setAutoStop(boolean on) {
        c.getSharedPreferences("keephz", 0).edit().putBoolean("auto_stop", on).apply();
        log("Automatic thermal stop " + (on ? "enabled" : "disabled"));
    }

    /** Settings > Display > Screen refresh rate on MagicOS: 0 Standard, 1 High, 2 Dynamic, 3 Medium (tablets); -1 when the system does not say. */
    int refreshSetting() {
        try { return Settings.Secure.getInt(c.getContentResolver(), "hw_screen_freq", -1); }
        catch (SecurityException e) { return -1; }
    }

    synchronized void sessionStart() {
        sessionActive = true;
        lowSetting = -1;
        lowest = 0;
        sessionStartedMs = System.currentTimeMillis();
        lastTickMs = SystemClock.elapsedRealtime();
        duration = high = observed = 0;
        peak = Double.NaN;
        rows.clear();
    }

    synchronized void sessionEnd() { sessionActive = false; }

    @Override public void run() {
        try { tick(); } catch (Exception e) { log("Monitor: " + e); }
        main.postDelayed(this, 1000);
    }

    private synchronized void tick() throws Exception {
        long now = SystemClock.elapsedRealtime();
        boolean recording = RecorderService.isRecording();
        JSONObject s = new JSONObject().put("timestamp", System.currentTimeMillis() / 1000.0).put("engine_running", recording);
        double hz = c.getSystemService(DisplayManager.class).getDisplay(0).getRefreshRate();
        s.put("hz", Math.round(hz * 100) / 100.0);

        Intent b = c.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        double temp = Double.NaN;
        if (b != null) {
            temp = b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, -1) / 10.0;
            int status = b.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
            s.put("battery_c", temp)
             .put("battery_percent", 100.0 * b.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / b.getIntExtra(BatteryManager.EXTRA_SCALE, 100))
             .put("charging", status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL);
            long current = c.getSystemService(BatteryManager.class).getLongProperty(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW);
            if (current != Long.MIN_VALUE && current != 0) {
                // Android says microamps; some firmwares report milliamps.
                double ma = Math.abs(current) > 20_000 ? current / 1000.0 : current;
                s.put("current_ma", ma).put("power_w", Math.abs(ma) * b.getIntExtra(BatteryManager.EXTRA_VOLTAGE, 0) / 1e6);
            }
        }
        int thermal = c.getSystemService(PowerManager.class).getCurrentThermalStatus();
        s.put("thermal_status", thermal).put("thermal_label", thermal >= 0 && thermal < THERMAL.length ? THERMAL[thermal] : "Unknown");

        JSONObject r = RecorderService.snapshot();
        if (recording) {
            s.put("capture_fps", r.optDouble("fps", 0)).put("video_mbps", r.optDouble("mbps", 0)).put("audio_lag_ms", r.optDouble("audio_lag_ms", 0));
        }
        sample = s;
        history.add(s);
        while (history.size() > 600) history.removeFirst();

        if (sessionActive) {
            double dt = Math.min(5, (now - lastTickMs) / 1000.0);
            duration += dt;
            observed += dt;
            if (hz >= 119) high += dt;
            else {
                lowSetting = refreshSetting();
                lowest = lowest == 0 ? hz : Math.min(lowest, hz);
            }
            if (!Double.isNaN(temp)) peak = Double.isNaN(peak) ? temp : Math.max(peak, temp);
            rows.add(new JSONObject(s.toString()).put("elapsed_s", Math.round(duration * 10) / 10.0));
        }
        lastTickMs = now;

        if (recording && autoStop() && "critical".equals(level())) {
            if (criticalSinceMs == 0) criticalSinceMs = now;
            if (now - criticalSinceMs >= HOLD_S * 1000L) {
                criticalSinceMs = 0;
                log("Automatic thermal stop: critical for " + HOLD_S + " s");
                c.startService(new Intent(c, RecorderService.class).setAction(RecorderService.STOP));
            }
        } else criticalSinceMs = 0;
    }

    private String level() {
        double t = sample.optDouble("battery_c", 0);
        int status = sample.optInt("thermal_status", 0);
        if (t >= CRITICAL_BATTERY_C || status >= 3) return "critical";
        if (t >= WARNING_BATTERY_C || status >= 1) return "warning";
        return "normal";
    }

    synchronized JSONObject state() throws Exception {
        JSONObject recording = RecorderService.snapshot();
        JSONObject session = new JSONObject().put("active", sessionActive)
                .put("duration_s", duration).put("high_hz_s", high).put("observed_s", observed).put("refresh_setting", lowSetting).put("lowest_hz", lowest)
                .put("unknown_s", Math.max(0, duration - observed));
        if (sessionStartedMs > 0) session.put("started_at", sessionStartedMs / 1000);
        if (duration > 0) session.put("percent_120", 100 * high / duration);
        if (!Double.isNaN(peak)) session.put("peak_temperature_c", peak);
        JSONArray logs = new JSONArray();
        synchronized (Monitor.class) { for (String line : LOG) logs.put(line); }
        return new JSONObject().put("sample", sample).put("history", new JSONArray(history))
                .put("recording", recording).put("session", session).put("logs", logs)
                .put("error", RecorderService.error())
                .put("thermal", new JSONObject().put("level", level()).put("auto_stop", autoStop())
                        .put("hold_seconds", HOLD_S).put("limit_c", CRITICAL_BATTERY_C)
                        .put("critical_seconds", criticalSinceMs == 0 ? 0 : (SystemClock.elapsedRealtime() - criticalSinceMs) / 1000.0))
                .put("free_bytes", c.getFilesDir().getUsableSpace());
    }

    /** CSV of the last session into Downloads/KeepHz. */
    synchronized JSONObject export() throws Exception {
        if (rows.isEmpty()) throw new IllegalStateException("No recording session to export yet.");
        String[] fields = {"timestamp", "elapsed_s", "hz", "battery_c", "thermal_status", "engine_running", "capture_fps",
                "video_mbps", "audio_lag_ms", "battery_percent", "charging", "current_ma", "power_w"};
        StringBuilder out = new StringBuilder(String.join(",", fields)).append(",session_duration_s,session_high_hz_s,session_percent_120\n");
        for (JSONObject row : rows) {
            for (String f : fields) out.append(row.opt(f) == null ? "" : row.opt(f)).append(',');
            out.append(duration).append(',').append(high).append(',').append(duration > 0 ? 100 * high / duration : 0).append('\n');
        }
        String name = "session_" + new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.ROOT).format(new Date()) + ".csv";
        ContentValues v = new ContentValues();
        v.put(MediaStore.Downloads.DISPLAY_NAME, name);
        v.put(MediaStore.Downloads.MIME_TYPE, "text/csv");
        v.put(MediaStore.Downloads.RELATIVE_PATH, "Download/KeepHz");
        Uri uri = c.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
        try (OutputStream o = c.getContentResolver().openOutputStream(uri)) { o.write(out.toString().getBytes(StandardCharsets.UTF_8)); }
        return new JSONObject().put("path", "Download/KeepHz/" + name).put("rows", rows.size());
    }
}
