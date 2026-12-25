package it.keephz.probe;
import android.app.*; import android.content.Intent; import android.graphics.PixelFormat;
import android.hardware.display.*; import android.media.*; import android.media.projection.*; import android.os.*;
public class Cap extends Service {
  ImageReader reader; VirtualDisplay vd; int frames;
  @Override public IBinder onBind(Intent i) { return null; }
  @Override public int onStartCommand(Intent i, int f, int id) {
    getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("c", "probe", 2));
    startForeground(1, new Notification.Builder(this, "c").setContentTitle("KeepHz probe")
        .setSmallIcon(android.R.drawable.ic_media_play).build(), 32 /* mediaProjection */);
    Intent data = i.getParcelableExtra("data", Intent.class);
    MediaProjection p = getSystemService(MediaProjectionManager.class).getMediaProjection(i.getIntExtra("res", 0), data);
    Handler h = new Handler(getMainLooper());
    p.registerCallback(new MediaProjection.Callback() {}, h);
    String name = i.getStringExtra("name");
    reader = ImageReader.newInstance(1280, 576, PixelFormat.RGBA_8888, 3);
    reader.setOnImageAvailableListener(r -> { Image im = r.acquireLatestImage(); if (im != null) { frames++; im.close(); } }, h);
    vd = p.createVirtualDisplay(name, 1280, 576, 320, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, reader.getSurface(), null, h);
    android.util.Log.i("KeepHzProbe", "display name=" + name);
    h.postDelayed(new Runnable() { int last; public void run() {
      android.util.Log.i("KeepHzProbe", "name=" + name + " fps=" + (frames - last) / 2); last = frames; h.postDelayed(this, 2000); } }, 2000);
    return START_NOT_STICKY;
  }
}
