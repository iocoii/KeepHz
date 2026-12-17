package com.honor.bypass;
import android.content.Context;
import android.media.AudioManager;
import java.lang.reflect.Method;
/** Negative control: capture a playback mix for a UID that plays nothing. */
public class NoMicProbe {
    public static void main(String[] a) throws Exception {
        Class.forName("android.os.Looper").getMethod("prepare").invoke(null);
        Class<?> at = Class.forName("android.app.ActivityThread");
        Object t = at.getMethod("systemMain").invoke(null);
        Context sys = (Context) at.getMethod("getSystemContext").invoke(t);
        AudioManager am = (AudioManager) sys.getSystemService(Context.AUDIO_SERVICE);
        for (String p : new String[]{"android.media.property.OUTPUT_LATENCY",
                "android.media.property.OUTPUT_FRAMES_PER_BUFFER", "android.media.property.OUTPUT_MILLIVOLTS_FULL_SCALE"}) {
            try { System.out.println("prop " + p + " = " + am.getProperty(p)); } catch (Throwable e) { System.out.println("prop " + p + " ERR"); }
        }
        try {
            Object c = AudioManager.class.getDeclaredField("PROPERTY_OUTPUT_LATENCY").get(null);
            System.out.println("hidden PROPERTY_OUTPUT_LATENCY = " + c);
        } catch (Throwable e) { System.out.println("hidden PROPERTY_OUTPUT_LATENCY not present"); }
        ShellContext ctx = new ShellContext(sys);
        for (String uid : new String[]{"10217"}) {
            int u = Integer.parseInt(uid);
            long nz = 0, tot = 0; int blocks = 0; long firstPts = 0, lastPts = 0;
            try (PlaybackAudioCapture cap = PlaybackAudioCapture.create(ctx, u)) {
                byte[] buf = new byte[4096];
                long end = System.currentTimeMillis() + 2500;
                while (System.currentTimeMillis() < end) {
                    PlaybackAudioCapture.ReadResult r = cap.read(buf);
                    if (r.size <= 0) break;
                    if (firstPts == 0) firstPts = r.presentationTimeUs;
                    if (blocks < 6 || blocks % 40 == 0)
                        System.out.printf("   blk%-3d D=%d frames (%.1f ms) pts=%d wall=%d%n", blocks,
                            r.queueFrames, r.queueFrames*1000.0/48000, r.presentationTimeUs, System.nanoTime()/1000);
                    lastPts = r.presentationTimeUs;
                    for (int i = 0; i < r.size; i++) if (buf[i] != 0) nz++;
                    tot += r.size; blocks++;
                }
            } catch (Throwable e) { System.out.println("uid " + u + " FAILED: " + e); continue; }
            double frac = tot == 0 ? 0 : (double) nz / tot;
            System.out.printf("uid=%d blocks=%d bytes=%d nonzero=%.4f  pts_span=%.1fms%n", u, blocks, tot, frac, (lastPts-firstPts)/1000.0);
            System.out.flush();
        }
    }
}
