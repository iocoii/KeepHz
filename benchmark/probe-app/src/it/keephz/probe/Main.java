package it.keephz.probe;
import android.app.Activity; import android.content.Intent; import android.media.projection.*; import android.os.Bundle;
/* Plain app, no adb privileges: does the display NAME alone keep the panel high under MediaProjection? */
public class Main extends Activity {
  @Override public void onCreate(Bundle b) {
    super.onCreate(b);
    MediaProjectionManager m = getSystemService(MediaProjectionManager.class);
    startActivityForResult(m.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay()), 1);
  }
  @Override protected void onActivityResult(int req, int res, Intent data) {
    if (res != RESULT_OK) { finish(); return; }
    startForegroundService(new Intent(this, Cap.class).putExtra("res", res).putExtra("data", data)
        .putExtra("name", getIntent().getStringExtra("name")));
    Intent p = new Intent().setClassName("it.keephz.pattern", "it.keephz.pattern.Main").putExtra("hz", 120);
    new android.os.Handler(getMainLooper()).postDelayed(() -> { startActivity(p); finish(); }, 1500);
  }
}
