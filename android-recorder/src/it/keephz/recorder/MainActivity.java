package it.keephz.recorder;

import android.Manifest;
import android.app.NotificationManager;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.AppOpsManager;
import android.app.usage.UsageStats;
import android.app.usage.UsageStatsManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.content.res.Configuration;
import android.graphics.Insets;
import android.graphics.Color;
import android.hardware.display.DisplayManager;
import android.media.MediaCodecList;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.media.projection.MediaProjectionConfig;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.*;
import android.provider.DocumentsContract;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.Display;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.FrameLayout;
import android.widget.Toast;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.*;

/** The UI is one local page (assets/); this class answers the requests the web dashboard sent to its server. */
public class MainActivity extends Activity {
    private static final int PERMS = 1, CONSENT = 2;
    private WebView web;
    private JSONObject pending;
    private boolean fromSettings;
    private JSONObject doctor = new JSONObject();

    @Override public void onCreate(Bundle b) {
        super.onCreate(b);
        Monitor.get(this);
        if (b == null) new Thread(() -> RecorderService.clearUnfinished(getApplicationContext()), "keephz-tidy").start();
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.addJavascriptInterface(new Bridge(), "Android");
        web.loadUrl("file:///android_asset/index.html");
        // Android 15 draws apps under the system bars: keep the page clear of them.
        FrameLayout frame = new FrameLayout(this);
        boolean dark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        frame.setBackgroundColor(dark ? Color.rgb(27, 27, 27) : Color.WHITE);
        frame.addView(web);
        frame.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return WindowInsets.CONSUMED;
            }
            return insets;
        });
        setContentView(frame);
    }

    // The page must not cost the game anything while it is not on screen.
    @Override protected void onPause() { web.onPause(); web.pauseTimers(); super.onPause(); }
    @Override protected void onResume() { super.onResume(); web.onResume(); web.resumeTimers();
        if (!fromSettings) return;
        fromSettings = false;
        if (pending == null) return;
        if (audioAllowed()) askConsent(); else audioRefused();
    }

    private boolean audioAllowed() { return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED; }

    private boolean wantsAudio() { return pending.optBoolean("audio", true) || pending.optBoolean("voice"); }

    /** Android stops showing its question after two refusals: say what it is for, and offer the way out. */
    private void audioRefused() {
        boolean canAsk = shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO);
        new AlertDialog.Builder(this).setTitle("Record the sound too?")
                .setMessage("To record the sound of games and videos, Android asks for the microphone permission. KeepHz listens to the microphone only if you turn on Add my voice."
                        + (canAsk ? "" : "\n\nIn the settings, tap Permissions > Microphone > Allow, then come back here."))
                .setPositiveButton(canAsk ? "Allow" : "Open settings", (d, w) -> {
                    if (canAsk) { askPermissions(); return; }
                    fromSettings = true;
                    startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", getPackageName(), null)));
                })
                .setNegativeButton("Record without sound", (d, w) -> {
                    try { pending.put("audio", false).put("voice", false); } catch (org.json.JSONException impossible) { return; }
                    askConsent();
                })
                .setOnCancelListener(d -> pending = null).show();
    }

    private void askPermissions() {
        List<String> missing = new ArrayList<>();
        if (wantsAudio() && !audioAllowed())
            missing.add(Manifest.permission.RECORD_AUDIO);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            missing.add(Manifest.permission.POST_NOTIFICATIONS);
        if (missing.isEmpty()) askConsent();
        else requestPermissions(missing.toArray(new String[0]), PERMS);
    }

    @Override public void onRequestPermissionsResult(int code, String[] p, int[] r) {
        // Android may have recreated the page while the question was open: the choices are gone, ask again.
        if (code != PERMS || pending == null) return;
        if (!wantsAudio() || audioAllowed()) askConsent();
        else audioRefused();
    }

    private void askConsent() {
        // The button that saves a clip lives in the notification: without it this mode cannot work.
        if (pending.optInt("clip", 0) > 0 && !getSystemService(NotificationManager.class).areNotificationsEnabled()) {
            pending = null;
            new AlertDialog.Builder(this).setTitle("Turn on notifications")
                    .setMessage("The Save clip button is in the KeepHz notification. Allow notifications, then press Record again.")
                    .setPositiveButton("Open settings", (d, w) -> startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                            .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName())))
                    .setNegativeButton("Not now", null).show();
            return;
        }
        MediaProjectionManager m = getSystemService(MediaProjectionManager.class);
        startActivityForResult(Build.VERSION.SDK_INT >= 34
                ? m.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
                : m.createScreenCaptureIntent(), CONSENT);
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        if (code != CONSENT || pending == null) return;
        JSONObject pending = this.pending;
        this.pending = null;
        if (result != RESULT_OK) return;
        Intent i = new Intent(this, RecorderService.class).setAction(RecorderService.START)
                .putExtra("result", result).putExtra("data", data)
                .putExtra("fps", pending.optInt("fps", 60)).putExtra("bitrate", pending.optInt("bitrate", 10_000_000))
                .putExtra("gain", pending.optDouble("audio_gain_db", 0)).putExtra("height", pending.optInt("height", 1080))
                .putExtra("split", pending.optInt("split", 0)).putExtra("clip", pending.optInt("clip", 0))
                .putExtra("audio", pending.optBoolean("audio", true)).putExtra("voice", pending.optBoolean("voice")).putExtra("codec", pending.optString("codec", "hevc"));
        String pkg = pending.optString("game_package");
        if (!pkg.isEmpty()) {
            try { i.putExtra("uid", getPackageManager().getApplicationInfo(pkg, 0).uid); }
            catch (Exception e) {
                Monitor.log("App not found: " + pkg + ". Recording not started");
                Toast.makeText(this, "Not recording: the app you chose is no longer installed", Toast.LENGTH_LONG).show();
                return;
            }
        }
        startForegroundService(i);
    }

    private boolean usageAccess() {
        return getSystemService(AppOpsManager.class).checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS,
                android.os.Process.myUid(), getPackageName()) == AppOpsManager.MODE_ALLOWED;
    }

    /** Launcher apps, most recently used first when usage access is granted. */
    private JSONObject apps() throws Exception {
        PackageManager pm = getPackageManager();
        Map<String, Long> used = new HashMap<>();
        if (usageAccess()) {
            long now = System.currentTimeMillis();
            for (UsageStats u : getSystemService(UsageStatsManager.class).queryAndAggregateUsageStats(now - 7 * 86_400_000L, now).values())
                used.put(u.getPackageName(), u.getLastTimeUsed());
        }
        Map<String, String> found = new HashMap<>();
        for (ResolveInfo r : pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0))
            if (!getPackageName().equals(r.activityInfo.packageName))
                found.put(r.activityInfo.packageName, r.loadLabel(pm).toString());
        List<String> order = new ArrayList<>(found.keySet());
        order.sort((a, b) -> {
            int recent = Long.compare(used.getOrDefault(b, 0L), used.getOrDefault(a, 0L));
            return recent != 0 ? recent : found.get(a).compareToIgnoreCase(found.get(b));
        });
        JSONArray list = new JSONArray();
        for (String p : order) list.put(new JSONObject().put("package", p).put("label", found.get(p)));
        return new JSONObject().put("apps", list).put("usage_access", usageAccess());
    }

    private static void row(JSONArray rows, String label, String verdict, String detail) throws Exception {
        rows.put(new JSONObject().put("label", label).put("verdict", verdict).put("detail", detail));
    }

    private void runDoctor(int fps, int height, String codec) throws Exception {
        String type = "avc".equals(codec) ? MediaFormat.MIMETYPE_VIDEO_AVC : MediaFormat.MIMETYPE_VIDEO_HEVC;
        JSONArray rows = new JSONArray();
        Display d = getSystemService(DisplayManager.class).getDisplay(0);
        float top = 0;
        for (Display.Mode m : d.getSupportedModes()) top = Math.max(top, m.getRefreshRate());
        row(rows, "120 Hz panel", top >= 119 ? "OK" : "MISSING", "Highest mode offered to apps: " + Math.round(top) + " Hz");
        int setting = Monitor.get(this).refreshSetting();
        if (setting >= 0 && setting <= 3) row(rows, "Screen refresh rate", setting == 1 ? "OK" : "MISSING",
                "Set to " + new String[] {"Standard", "High", "Dynamic", "Medium"}[setting] + (setting == 1 ? "" : ". Choose High in Settings > Display"));
        DisplayMetrics m = new DisplayMetrics();
        d.getRealMetrics(m);
        int longSide = Math.max(m.widthPixels, m.heightPixels), shortSide = Math.min(m.widthPixels, m.heightPixels);
        int h = Math.min(height == 0 ? shortSide : height, shortSide) / 16 * 16;
        int w = Math.round(h * (float) longSide / shortSide / 16f) * 16;
        boolean encodes = false;
        for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
            if (!info.isEncoder() || !Arrays.asList(info.getSupportedTypes()).contains(type)) continue;
            encodes |= info.getCapabilitiesForType(type).getVideoCapabilities().areSizeAndRateSupported(w, h, fps);
        }
        row(rows, "avc".equals(codec) ? "H.264 encoder" : "H.265 encoder", encodes ? "OK" : "UNKNOWN", w + "×" + h + " at " + fps + " FPS" + (encodes ? "" : " is not declared by any encoder"));
        boolean audio = audioAllowed();
        row(rows, "Audio permission", audio ? "OK" : "MISSING", audio ? "Granted" : "Asked when you press Record");
        long free = RecorderService.freeSpace(this);
        row(rows, "Free space", free > 2e9 ? "OK" : "MISSING", String.format(Locale.US, "%.1f GB", free / 1e9));
        String chip = Build.VERSION.SDK_INT >= 31 ? Build.SOC_MODEL : Build.HARDWARE;
        row(rows, "Chip", "OK", chip);
        JSONObject s = Monitor.get(this).state().getJSONObject("session");
        row(rows, "Held 120 Hz while recording", !s.has("percent_120") ? "UNKNOWN" : s.getDouble("percent_120") > 95 ? "OK" : "MISSING",
                s.has("percent_120") ? String.format(Locale.US, "%.1f%% of the last recording", s.getDouble("percent_120")) : "Record once to find out");
        StringBuilder report = new StringBuilder(Build.MANUFACTURER + " " + Build.MODEL + "\nAndroid " + Build.VERSION.RELEASE + "\n" + Build.DISPLAY + "\n");
        for (int i = 0; i < rows.length(); i++) {
            JSONObject r = rows.getJSONObject(i);
            report.append(r.getString("verdict")).append("  ").append(r.getString("label")).append(": ").append(r.getString("detail")).append('\n');
        }
        doctor = new JSONObject().put("rows", rows).put("report", report.toString());
    }

    private static String magicOs() {
        try {
            return (String) Class.forName("android.os.SystemProperties").getMethod("get", String.class)
                    .invoke(null, "ro.build.version.magic");
        } catch (Exception e) { return ""; }
    }

    private void openFolder() {
        Uri folder = DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:Movies/KeepHz");
        try { startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(folder, DocumentsContract.Document.MIME_TYPE_DIR)); }
        catch (Exception e) {
            try { startActivity(Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_GALLERY)); }
            catch (Exception ignored) { Monitor.log("No app can open the folder: look in Movies/KeepHz"); }
        }
    }

    final class Bridge {
        @JavascriptInterface public String request(String path, String body) {
            try {
                JSONObject in = body.isEmpty() ? new JSONObject() : new JSONObject(body);
                Monitor monitor = Monitor.get(MainActivity.this);
                switch (path) {
                    case "status":
                        String os = magicOs();
                        return monitor.state().put("doctor", doctor)
                                .put("device", new JSONObject().put("model", Build.MODEL)
                                        .put("magicos", os.isEmpty() ? "Android " + Build.VERSION.RELEASE : os)
                                        .put("soc", Build.VERSION.SDK_INT >= 31 ? Build.SOC_MODEL : Build.HARDWARE))
                                .toString();
                    case "record":
                        pending = in;
                        runOnUiThread(MainActivity.this::askPermissions);
                        break;
                    case "finish":
                        startService(new Intent(MainActivity.this, RecorderService.class).setAction(RecorderService.STOP));
                        break;
                    case "doctor": runDoctor(in.optInt("fps", 60), in.optInt("height", 1080), in.optString("codec", "hevc")); break;
                    case "apps": return apps().toString();
                    case "usage-access": runOnUiThread(() -> startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))); break;
                    case "open-folder": runOnUiThread(MainActivity.this::openFolder); break;
                    case "settings": monitor.setAutoStop(in.getBoolean("auto_stop")); break;
                    case "export": return monitor.export().toString();
                    default: throw new IllegalArgumentException(path);
                }
                return "{}";
            } catch (Exception e) {
                try { return new JSONObject().put("failure", String.valueOf(e.getMessage())).toString(); }
                catch (Exception impossible) { return "{}"; }
            }
        }
    }
}
