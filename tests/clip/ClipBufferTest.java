package it.keephz.recorder;

import java.nio.ByteBuffer;
import java.util.List;
import java.util.Random;

/** Plain Java: the clip starts on a keyframe, lasts what was asked, and stays intact while new samples come in. */
public class ClipBufferTest {
    static byte[] data(long id, int size) {
        byte[] b = new byte[size];
        new Random(id).nextBytes(b);
        return b;
    }

    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }

    static void add(ClipBuffer b, long i, Random r) throws Exception {
        boolean video = i % 3 != 0, key = i % 90 == 1;
        int size = key ? 9000 : 200 + r.nextInt(1500);
        b.add(ByteBuffer.wrap(data(i, size)), size, i * 10_000, (int) i, video, key);
    }

    static int verify(ClipBuffer b, List<ClipBuffer.Sample> clip, int pauseEvery) throws Exception {
        int n = 0;
        for (ClipBuffer.Sample s : clip) {
            byte[] got = new byte[s.size];
            b.read(s).get(got);
            check(java.util.Arrays.equals(got, data(s.flags, s.size)), "sample " + s.flags + " was overwritten");
            b.saved(s);
            if (pauseEvery > 0 && ++n % pauseEvery == 0) Thread.sleep(1);
        }
        return clip.size();
    }

    public static void main(String[] a) throws Exception {
        ClipBuffer b = new ClipBuffer(ByteBuffer.allocateDirect(700_000));
        check(b.last(1_000_000).isEmpty(), "empty buffer");
        Random r = new Random(1);
        for (long i = 0; i < 20_000; i++) {
            add(b, i, r);
            if (i > 2000 && i % 997 == 0) {
                List<ClipBuffer.Sample> clip = b.last(2_000_000);
                long span = clip.get(clip.size() - 1).timeUs - clip.get(0).timeUs;
                check(clip.get(0).key, "starts on a keyframe");
                check(span >= 1_980_000 && span < 3_000_000, "length " + span);
                verify(b, clip, 0);
                b.done();
            }
        }
        // Saving slowly while another thread keeps adding, without a pause.
        final Throwable[] failed = new Throwable[1];
        final boolean[] stop = new boolean[1];
        Thread writer = new Thread(() -> {
            try { Random q = new Random(2); for (long i = 20_000; !stop[0]; i++) add(b, i, q); }
            catch (Throwable t) { failed[0] = t; }
        });
        writer.start();
        for (int k = 0; k < 40; k++) { verify(b, b.last(2_000_000), 40); b.done(); Thread.sleep(2); }
        stop[0] = true;
        writer.join(5000);
        check(!writer.isAlive() && failed[0] == null, "writer: " + failed[0]);
        System.out.println("ClipBuffer OK");
    }
}
