package it.keephz.pattern;
import android.app.Activity; import android.content.Context; import android.graphics.*; import android.os.Bundle;
import android.view.*;
/* Same geometry and Gray code as benchmark/pattern.html, drawn once per vsync. Extra "hz" picks the mode. */
public class Main extends Activity {
  @Override public void onCreate(Bundle b) {
    super.onCreate(b);
    int hz = getIntent().getIntExtra("hz", 120);
    Window w = getWindow();
    w.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    WindowManager.LayoutParams lp = w.getAttributes();
    lp.preferredRefreshRate = hz;
    for (Display.Mode m : getWindowManager().getDefaultDisplay().getSupportedModes())
      if (Math.abs(m.getRefreshRate() - hz) < 1) lp.preferredDisplayModeId = m.getModeId();
    lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
    w.setAttributes(lp);
    w.setDecorFitsSystemWindows(false);
    w.getDecorView().post(() -> w.getInsetsController().hide(WindowInsets.Type.systemBars()));
    setContentView(new Pattern(this, hz));
  }
  static class Pattern extends SurfaceView implements SurfaceHolder.Callback, Choreographer.FrameCallback {
    final int hz; int id; boolean on; final Paint p = new Paint();
    Pattern(Context c, int hz) { super(c); this.hz = hz; getHolder().addCallback(this); }
    public void surfaceCreated(SurfaceHolder h) {
      h.getSurface().setFrameRate(hz, Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
      on = true; Choreographer.getInstance().postFrameCallback(this);
    }
    public void surfaceChanged(SurfaceHolder h, int f, int w, int hh) {}
    public void surfaceDestroyed(SurfaceHolder h) { on = false; }
    public void doFrame(long t) {
      if (!on) return;
      Choreographer.getInstance().postFrameCallback(this);
      Canvas c = getHolder().lockHardwareCanvas(); if (c == null) return;
      float w = c.getWidth(), h = c.getHeight();
      int gray = id ^ (id >>> 1);
      int[] bits = new int[20]; bits[0] = 1; bits[19] = 1;
      for (int i = 0; i < 16; i++) bits[2 + i] = (gray >>> (15 - i)) & 1;
      c.drawColor(0xff333333);
      float[] rows = {0.35f, 0.65f};
      for (int r = 0; r < 2; r++) for (int i = 0; i < 20; i++) {
        p.setColor((bits[i] ^ r) != 0 ? Color.WHITE : Color.BLACK);
        float x = (0.25f + i * 0.025f) * w;
        c.drawRect(x, (rows[r] - 0.06f) * h, x + 0.025f * w + 1, (rows[r] + 0.06f) * h, p);
      }
      getHolder().unlockCanvasAndPost(c);
      id = (id + 1) & 65535;
    }
  }
}
