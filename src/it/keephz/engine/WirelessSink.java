package it.keephz.engine;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;

/**
 * Outbound MPEG-TS transport, used when the tablet dials a PC over Wi-Fi.
 *
 * MpegTsMuxer broadcasts to each sink while holding its lock, so a stalled
 * Wi-Fi socket must never be written to inline: it would freeze the encoder
 * loop and the local USB clients too. This sink therefore copies whole
 * 188-byte TS packets into a bounded ring and lets a dedicated thread own the
 * socket. Nothing here touches the encoder or the muxer, which is why the
 * USB path keeps working byte-for-byte while this runs alongside it.
 *
 * When the ring overflows (a Wi-Fi hiccup slower than the encoder), the
 * oldest packets go: fresh frames beat a growing backlog, and each overflow
 * asks the video encoder for an IDR so the far-end decoder recovers from the
 * gap instead of artifacting until the next keyframe. The same request fires
 * after a reconnect, together with a ring flush, so a re-dialled link never
 * replays stale media.
 */
public class WirelessSink extends OutputStream implements AutoCloseable {

    private static final int PACKET_SIZE = 188;
    /** Power of two so the ring can wrap with a mask. */
    private static final int RING_PACKETS = 8192;
    private static final int RING_MASK = RING_PACKETS - 1;
    /** ~1.2 s of video at 10 Mbps / ~0.65 s at 19 Mbps: rides out a Wi-Fi
     *  retransmit burst or a briefly descheduled receiver without dropping
     *  anything, and still bounds the latency if the link truly dies. */
    private static final int RING_BYTES = RING_PACKETS * PACKET_SIZE;
    private static final int BATCH_PACKETS = 64;
    private static final int CONNECT_TIMEOUT_MS = 1500;
    /**
     * Minimum rest after a link that died. Without it a peer that accepts and
     * immediately resets (a half-dead tunnel, for instance) turns into a hot
     * reconnect loop that happily pushes hundreds of Mbps into a black hole.
     */
    private static final long LINK_LOSS_BACKOFF_MS = 500;

    private final String host;
    private final int port;
    private final byte[][] ring = new byte[RING_PACKETS][PACKET_SIZE];
    private final byte[] staging = new byte[PACKET_SIZE];
    private int staged;
    private final Object lock = new Object();
    private final Runnable keyframeRequest;

    private int head;
    private int tail;
    private volatile boolean connected;
    private volatile boolean closed;

    private long droppedPackets;
    private long overflowEvents;
    private long lastKeyframeRequestMs;
    private long connectAttempts;
    private volatile long bytesSent;
    private long sampleBytes;
    private long sampleNanos;
    private Socket socket;
    private OutputStream out;
    private final Thread writer;

    public WirelessSink(String host, int port, Runnable keyframeRequest) {
        this.host = host;
        this.port = port;
        this.keyframeRequest = keyframeRequest;
        this.writer = new Thread(this::run, "keephz-wireless");
        this.writer.setDaemon(true);
        this.writer.start();
    }

    /**
     * The muxer calls this with one TS packet at a time (PAT/PMT and PES
     * packets alike), which keeps drop granularity packet-exact and the
     * far-end alignment intact. Odd-sized writes are still handled: they are
     * re-assembled into whole packets in {@link #staging} so a drop can never
     * split a TS packet and desynchronise the receiver.
     */
    @Override
    public void write(byte[] data, int offset, int length) throws IOException {
        if (closed) throw new IOException("wireless sink is closed");
        if (length <= 0) return;
        // Data produced while the link is down would only be stale by the time
        // it reconnects, so drop it immediately instead of filling the ring.
        if (!connected) {
            staged = 0;
            return;
        }
        if (staged == 0 && length % PACKET_SIZE == 0) {
            enqueue(data, offset, length);
            return;
        }
        for (int i = 0; i < length; i++) {
            staging[staged++] = data[offset + i];
            if (staged == PACKET_SIZE) {
                enqueue(staging, 0, PACKET_SIZE);
                staged = 0;
            }
        }
    }

    @Override
    public void write(int b) throws IOException {
        if (closed) throw new IOException("wireless sink is closed");
        if (!connected) {
            staged = 0;
            return;
        }
        staging[staged++] = (byte) b;
        if (staged == PACKET_SIZE) {
            enqueue(staging, 0, PACKET_SIZE);
            staged = 0;
        }
    }

    private void enqueue(byte[] data, int offset, int length) {
        synchronized (lock) {
            if (!connected) return;
            boolean wasEmpty = head == tail;
            for (int i = 0; i < length; i += PACKET_SIZE) {
                if (head - tail == RING_PACKETS) {
                    // Drop the oldest packet: on a lossy Wi-Fi path fresh beats
                    // complete, and the keyframe request makes the gap recover.
                    tail++;
                    droppedPackets++;
                    overflowEvents++;
                    requestKeyframe();
                }
                System.arraycopy(data, offset + i, ring[head & RING_MASK], 0, PACKET_SIZE);
                head++;
            }
            if (wasEmpty && head != tail) lock.notifyAll();
        }
    }

    @Override
    public void flush() {
        // Deliberately a no-op: the writer thread batches flushes itself.
    }

    private void run() {
        byte[] batch = new byte[BATCH_PACKETS * PACKET_SIZE];
        while (!closed) {
            if (!ensureConnected()) break;
            int bytes = drainBatch(batch);
            if (bytes == 0) continue;
            try {
                out.write(batch, 0, bytes);
                out.flush();
                bytesSent += bytes;
            } catch (IOException e) {
                logLine("[!] Wireless link lost: " + e);
                disconnect();
                try {
                    Thread.sleep(LINK_LOSS_BACKOFF_MS);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                    break;
                }
            }
        }
        disconnect();
    }

    /** Blocks with backoff until the PC accepts us; false when shutting down. */
    private boolean ensureConnected() {
        if (connected) return true;
        long backoffMs = 500;
        while (!closed) {
            connectAttempts++;
            Socket candidate = new Socket();
            try {
                candidate.setTcpNoDelay(true);
                candidate.setKeepAlive(true);
                candidate.connect(new InetSocketAddress(host, port), CONNECT_TIMEOUT_MS);
                synchronized (lock) {
                    // Anything queued while offline is dead by now.
                    head = tail = 0;
                    socket = candidate;
                    out = candidate.getOutputStream();
                    connected = true;
                }
                logLine("[+] Wireless link up -> " + host + ":" + port
                        + " (attempt " + connectAttempts + ")");
                // The receiver needs a decoder entry point, and PAT/PMT are
                // already repeated in-band every 500 ms by the muxer.
                requestKeyframe();
                sampleBytes = 0;
                sampleNanos = System.nanoTime();
                return true;
            } catch (IOException e) {
                try { candidate.close(); } catch (IOException ignored) { }
                try {
                    Thread.sleep(backoffMs);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                    return false;
                }
                if (closed) return false;
                backoffMs = Math.min(backoffMs * 2, 5000);
                if (connectAttempts == 1 || connectAttempts % 20 == 0) {
                    logLine("[*] Wireless link not established yet (" + host + ":" + port
                            + "): " + e);
                }
            }
        }
        return false;
    }

    /** Copies up to one batch out of the ring, waiting briefly for data. */
    private int drainBatch(byte[] batch) {
        int written = 0;
        long deadline = System.nanoTime() + 20_000_000L;
        synchronized (lock) {
            if (!connected) return 0;
            while (written < batch.length) {
                if (head == tail) {
                    if (written > 0) break;
                } else {
                    System.arraycopy(ring[tail & RING_MASK], 0, batch, written, PACKET_SIZE);
                    tail++;
                    written += PACKET_SIZE;
                    continue;
                }
                if (System.nanoTime() >= deadline) break;
                try {
                    // Bounded sleep; enqueue() notifies early so this rarely
                    // costs the full 20 ms.
                    lock.wait(20);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                    return 0;
                }
            }
        }
        if (written > 0 && !connected) return 0;
        return written;
    }

    private void disconnect() {
        Socket stale;
        synchronized (lock) {
            connected = false;
            stale = socket;
            socket = null;
            out = null;
            head = tail = 0;
        }
        if (stale != null) {
            try {
                stale.close();
            } catch (IOException ignored) {
            }
        }
    }

    private void requestKeyframe() {
        if (keyframeRequest == null) return;
        // A sustained overflow would otherwise ask for an IDR per dropped
        // packet; one every half second is plenty to re-open the GOP.
        long now = System.currentTimeMillis();
        if (now - lastKeyframeRequestMs < 500) return;
        lastKeyframeRequestMs = now;
        try {
            keyframeRequest.run();
        } catch (Throwable ignored) {
            // A missing IDR only delays recovery; the stream itself is intact.
        }
    }

    /** Media rate pushed over the link since the previous call, in kbps. */
    public double sampleRateKbps() {
        long now = System.nanoTime();
        long total = bytesSent;
        double rate = sampleNanos == 0 ? 0.0
                : (total - sampleBytes) * 8_000_000.0 / (now - sampleNanos);
        sampleBytes = total;
        sampleNanos = now;
        return rate;
    }

    public boolean isConnected() {
        return connected;
    }

    public long getDroppedPackets() {
        return droppedPackets;
    }

    public long getOverflowEvents() {
        return overflowEvents;
    }

    public long getConnectAttempts() {
        return connectAttempts;
    }

    public String getTarget() {
        return host + ":" + port;
    }

    public int getRingBytes() {
        synchronized (lock) {
            return (head - tail) * PACKET_SIZE;
        }
    }

    /** Snapshot line for the stats file and logcat. */
    public String describe() {
        return "Wireless " + (connected ? "UP" : "DOWN") + " -> " + host + ":" + port
                + " | " + String.format("%.2f Mbps", sampleRateKbps() / 1000.0)
                + " | ring " + (RING_BYTES / 1024) + " KB"
                + " | drops " + droppedPackets + " (" + overflowEvents + " overflows)"
                + " | connects " + connectAttempts;
    }

    private static void logLine(String message) {
        System.out.println("[KeepHz] " + message);
    }

    @Override
    public void close() {
        closed = true;
        synchronized (lock) {
            lock.notifyAll();
        }
        writer.interrupt();
        disconnect();
    }
}
