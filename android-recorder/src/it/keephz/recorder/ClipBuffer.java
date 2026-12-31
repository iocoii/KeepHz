package it.keephz.recorder;

import java.nio.ByteBuffer;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;

/**
 * The last moments of a recording, already encoded, in a block of memory that is reused in a circle.
 * One thread can save a clip while the others keep adding: a sample that is still to be saved is never overwritten.
 */
final class ClipBuffer {
    static final class Sample {
        long order, timeUs;
        int offset, size, flags;
        boolean video, key;
    }

    private final ByteBuffer memory;
    private final ArrayDeque<Sample> samples = new ArrayDeque<>();
    private int next;
    private long added, savingFrom = Long.MAX_VALUE, bytes;

    ClipBuffer(ByteBuffer memory) { this.memory = memory; }

    synchronized void add(ByteBuffer data, int size, long timeUs, int flags, boolean video, boolean key) throws InterruptedException {
        if (size > memory.capacity()) return;
        while (true) {
            boolean wrap = next + size > memory.capacity();
            int start = wrap ? 0 : next;
            Sample old = samples.peekFirst();
            boolean inTheWay = old != null && (wrap && old.offset >= next || old.offset < start + size && start < old.offset + old.size);
            if (!inTheWay) { next = start; break; }
            if (old.order >= savingFrom) { wait(); continue; }
            samples.removeFirst();
            bytes -= old.size;
        }
        Sample s = new Sample();
        s.order = added++;
        s.timeUs = timeUs; s.offset = next; s.size = size; s.flags = flags; s.video = video; s.key = key;
        ByteBuffer to = memory.duplicate();
        to.position(next);
        to.put(data);
        next += size;
        bytes += size;
        samples.addLast(s);
    }

    synchronized long bytes() { return bytes; }

    /** The samples of the last keepUs, from a video keyframe on. They stay in place until saved() or done() lets them go. */
    synchronized List<Sample> last(long keepUs) {
        long end = 0;
        for (Sample s : samples) if (s.video) end = Math.max(end, s.timeUs);
        Sample first = null;
        for (Sample s : samples) if (s.key && (first == null || s.timeUs <= end - keepUs)) first = s;
        List<Sample> clip = new ArrayList<>();
        if (first == null) return clip;
        for (Sample s : samples) if (s.order >= first.order && s.timeUs >= first.timeUs) clip.add(s);
        savingFrom = first.order;
        return clip;
    }

    ByteBuffer read(Sample s) {
        ByteBuffer from = memory.duplicate();
        from.limit(s.offset + s.size).position(s.offset);
        return from.slice();
    }

    synchronized void saved(Sample s) { savingFrom = s.order + 1; notifyAll(); }

    synchronized void done() { savingFrom = Long.MAX_VALUE; notifyAll(); }
}
