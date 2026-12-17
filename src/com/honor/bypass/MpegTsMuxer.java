package com.honor.bypass;

import java.io.BufferedOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Dependency-free MPEG-TS multiplexer for HEVC (H.265) and AAC audio.
 * 
 * Accepts encoded HEVC Annex-B access units and raw AAC access units,
 * produces a standards-compliant low-latency MPEG-TS stream.
 * 
 * Stream configuration:
 * - PAT PID 0x0000
 * - PMT PID 0x1000
 * - Video: HEVC stream type 0x24, PID 0x101 (carries PCR)
 * - Audio: AAC stream type 0x0F, PID 0x102
 * 
 * Thread-safe for multi-client OutputStream management.
 */
public class MpegTsMuxer {

    // TS constants
    private static final int TS_PACKET_SIZE = 188;
    private static final int TS_SYNC_BYTE = 0x47;
    private static final int TS_NULL_PID = 0x1FFF;

    // PIDs
    private static final int PAT_PID = 0x0000;
    private static final int PMT_PID = 0x1000;
    private static final int VIDEO_PID = 0x0101;
    private static final int AUDIO_PID = 0x0102;

    // Stream types (ISO/IEC 13818-1)
    private static final int STREAM_TYPE_HEVC = 0x24;  // H.265/HEVC
    private static final int STREAM_TYPE_AAC = 0x0F;   // ISO/IEC 13818-7 (AAC)

    // PES stream IDs
    private static final int PES_VIDEO_STREAM_ID = 0xE0;  // Video stream 0
    private static final int PES_AUDIO_STREAM_ID = 0xC0;  // Audio stream 0

    // Continuity counters (per PID)
    private int patContinuity = 0;
    private int pmtContinuity = 0;
    private int videoContinuity = 0;
    private int audioContinuity = 0;

    // PCR tracking
    private long lastPcrTimeUs = 0;
    private static final int PCR_PID = VIDEO_PID;

    // Client management.
    //
    // The HEVC encoder runs intra-refresh with i-frame-interval=-1, so by design there is
    // never a periodic IDR: that is what keeps the picture smooth. When a client joins we
    // ask the codec for a single IDR (request-sync) and the encoder answers within one
    // frame, with VPS/SPS/PPS prepended to it. Between the socket being accepted and that
    // IDR there is however a window of one or two access units belonging to the running
    // GOP, and those are P-frames referencing pictures this client has never seen - which
    // is exactly the "Could not find ref with POC 0 / First slice in a frame missing /
    // Error constructing the frame RPS" greeting a late joiner gets.
    //
    // So each client carries a gate: video AUs are withheld until an AU containing an IRAP
    // (NAL 16..21) has been observed, i.e. the client's byte stream starts at a random
    // access point instead of mid-chain. The gate has a timeout: if the encoder ever fails
    // to honour request-sync, the client is released anyway and behaves like before,
    // because a slightly corrupted picture is much better than a black one.
    private static final class Client {
        final OutputStream out;
        final long joinedAtUs;
        boolean awaitingIdr;
        Client(OutputStream out, long joinedAtUs) {
            this.out = out;
            this.joinedAtUs = joinedAtUs;
            this.awaitingIdr = true;
        }
    }

    // How long to hold a new client back for its IDR before giving up and streaming anyway.
    private static final long SYNC_GATE_TIMEOUT_US = 3_000_000L;

    // Last random-access picture we ever muxed, kept so a client that joins while the
    // source is frozen still gets a decodable frame immediately. An IDR is self-contained:
    // replaying one that is seconds old shows a slightly stale still image, which is what
    // "static screen" should look like - not a black window waiting for encoder activity
    // that will not come until something on the display changes.
    private byte[] lastIdrAu = null;
    private int lastIdrLen = 0;
    private volatile boolean catchUpPending = false;
    private long lastVideoPtsUs = Long.MIN_VALUE;

    // libavformat needs ~193 KB of this stream to detect the HEVC track, so a single
    // replay is not always enough: a flat home-screen IDR can compress to tens of KB.
    // Repeat the cached picture until this many bytes have been offered to the joiner.
    private static final int CATCH_UP_TARGET_BYTES = 400_000;
    private static final int CATCH_UP_MAX_REPEATS = 8;

    private final CopyOnWriteArrayList<Client> clients = new CopyOnWriteArrayList<>();
    private volatile boolean closed = false;

    // Precomputed PAT and PMT packets
    private final byte[] patPacket;
    private final byte[] pmtPacket;
    private final boolean withAudio;
    private final boolean replayOnJoin;

    // Tables are repeated in-band so reconnecting/probing clients lock quickly.
    private long lastTablesPtsUs = Long.MIN_VALUE;
    private long timestampOriginUs = Long.MIN_VALUE;

    /**
     * Construct a new MpegTsMuxer.
     */
    public MpegTsMuxer() {
        this(true, true);
    }

    public MpegTsMuxer(boolean withAudio, boolean replayOnJoin) {
        this.withAudio = withAudio;
        this.replayOnJoin = replayOnJoin;
        this.patPacket = buildPatPacket();
        this.pmtPacket = buildPmtPacket();
    }

    /**
     * Add a new client OutputStream. Client will immediately receive PAT and PMT.
     * @param client the OutputStream to receive MPEG-TS data
     * @throws IOException if writing PAT/PMT fails
     */
    public synchronized void addClient(OutputStream client) throws IOException {
        if (closed) throw new IOException("Muxer is closed");
        client.write(patPacket);
        client.write(pmtPacket);
        client.flush();
        clients.add(new Client(client, System.nanoTime() / 1000L));
        if (replayOnJoin && lastIdrAu != null) catchUpPending = true;
    }

    /**
     * True when a client joined and the cached random-access picture has not been replayed
     * yet. The encoder thread replays it inside the next access unit; when the source is
     * frozen there is no next access unit, so a timer calls sendCatchUp() instead.
     */
    public boolean catchUpPending() {
        return catchUpPending && lastIdrAu != null;
    }

    /**
     * Replay the cached IDR to every client. Doing it for everybody (not only for the new
     * one) keeps the per-PID continuity counters contiguous: a muxer cannot afford clients
     * that have seen different packet sequences.
     */
    public synchronized void sendCatchUp() throws IOException {
        if (!catchUpPending()) return;
        catchUpPending = false;
        if (closed || clients.isEmpty()) return;
        long base = (lastVideoPtsUs == Long.MIN_VALUE ? 0 : lastVideoPtsUs) + 16667L;
        writeCatchUpPictures(base);
    }

    private void writeCatchUpPictures(long beforePtsUs) throws IOException {
        int repeats = Math.min(CATCH_UP_MAX_REPEATS,
                Math.max(1, CATCH_UP_TARGET_BYTES / Math.max(1, lastIdrLen)));
        for (int i = repeats; i >= 1; i--) {
            long pts = beforePtsUs - i * 1000L;   // strictly below the real frame to come
            List<byte[]> packets = packetizePes(
                    buildVideoPes(lastIdrAu, 0, lastIdrLen, pts), VIDEO_PID, true, pts);
            videoContinuity = (videoContinuity + packets.size()) & 0x0F;
            for (Client c : clients) {
                if (c.awaitingIdr) c.awaitingIdr = false;   // this IS its random access point
            }
            broadcast(packets);
        }
    }

    public synchronized void addClient(java.net.Socket socket) throws IOException {
        // Packetize in Java but write in large access-unit batches. Without this
        // buffer a 4 Mbps stream performs roughly 2,700 tiny 188-byte socket
        // writes per second, wasting CPU and waking the kernel unnecessarily.
        addClient(new BufferedOutputStream(socket.getOutputStream(), 64 * 1024));
    }

    /**
     * Remove a client OutputStream.
     * @param client the OutputStream to remove
     * @return true if the client was present and removed
     */
    public synchronized boolean removeClient(OutputStream client) {
        for (Client c : clients) {
            if (c.out == client) return clients.remove(c);
        }
        return false;
    }

    /**
     * Get the current number of connected clients.
     * @return number of active clients
     */
    public int clientCount() {
        return clients.size();
    }

    /**
     * Write a video access unit (HEVC Annex-B NAL units).
     * @param data encoded HEVC data in Annex-B format (start codes present)
     * @param offset offset into data array
     * @param length length of data
     * @param presentationTimeUs monotonic presentation timestamp in microseconds
     * @throws IOException if writing fails
     */
    public synchronized void writeVideo(byte[] data, int offset, int length, long presentationTimeUs) throws IOException {
        if (closed) {
            throw new IOException("Muxer is closed");
        }
        if (clients.isEmpty()) {
            return;
        }

        presentationTimeUs = normalizeTimestamp(presentationTimeUs);
        if (lastTablesPtsUs == Long.MIN_VALUE || presentationTimeUs - lastTablesPtsUs >= 500000) {
            broadcastTables();
            lastTablesPtsUs = presentationTimeUs;
        }
        // Broadcast to all clients, except the ones still waiting for their IDR. Gating at
        // whole-access-unit granularity keeps every client's byte stream contiguous from its
        // own first video packet, so continuity counters stay consistent.
        boolean randomAccess = containsRandomAccess(data, offset, length);

        // Keep the newest random-access picture around: it is the only thing that can start
        // a client which joins while the display is frozen and the encoder is idle.
        if (randomAccess && length > 0 && length <= (8 << 20)) {
            if (lastIdrAu == null || lastIdrAu.length < length + 65536) {
                lastIdrAu = new byte[length + 65536];
            }
            System.arraycopy(data, offset, lastIdrAu, 0, length);
            lastIdrLen = length;
            catchUpPending = false;   // a real IDR just went out, nobody needs a replay
        }
        lastVideoPtsUs = presentationTimeUs;

        long nowUs = System.nanoTime() / 1000L;
        if (catchUpPending && lastIdrAu != null && !randomAccess) {
            // Someone joined and the only IDR we have is the cached one: put it on the wire
            // for every client (shared continuity counters) just before the live picture.
            catchUpPending = false;
            writeCatchUpPictures(presentationTimeUs);
        }
        // Allocate continuity counters in wire order, after any catch-up frames.
        byte[] pesData = buildVideoPes(data, offset, length, presentationTimeUs);
        List<byte[]> tsPackets = packetizePes(pesData, VIDEO_PID, true, presentationTimeUs);
        videoContinuity = (videoContinuity + tsPackets.size()) & 0x0F;
        broadcastVideo(tsPackets, randomAccess, nowUs);
    }

    /**
     * True when this Annex-B access unit contains an IRAP NAL (IDR_W_RADL, IDR_N_LP or
     * CRA_NUT, plus the reserved leading types): a picture a decoder can start from.
     */
    private static boolean containsRandomAccess(byte[] data, int offset, int length) {
        int end = offset + length;
        for (int i = offset; i + 4 < end; i++) {
            if (data[i] != 0 || data[i + 1] != 0) continue;
            int nalPos;
            if (data[i + 2] == 1) {
                nalPos = i + 3;
            } else if (data[i + 2] == 0 && data[i + 3] == 1) {
                nalPos = i + 4;
            } else {
                continue;
            }
            if (nalPos + 1 < end) {
                int type = (data[nalPos] >> 1) & 0x3F;
                if (type >= 16 && type <= 21) return true;
            }
            i = nalPos;
        }
        return false;
    }

    private void broadcastVideo(List<byte[]> packets, boolean randomAccess, long nowUs) {
        if (packets.isEmpty()) return;
        List<Client> toRemove = null;
        for (Client c : clients) {
            if (c.awaitingIdr) {
                if (!randomAccess && (nowUs - c.joinedAtUs) < SYNC_GATE_TIMEOUT_US) {
                    continue;
                }
                c.awaitingIdr = false;
                System.out.println("[KeepHz] client " + c.joinedAtUs
                        + " started at " + (randomAccess ? "IDR" : "mid-GOP after gate timeout"));
            }
            try {
                for (byte[] packet : packets) c.out.write(packet);
                c.out.flush();
            } catch (IOException e) {
                if (toRemove == null) toRemove = new ArrayList<>();
                toRemove.add(c);
            }
        }
        if (toRemove != null) clients.removeAll(toRemove);
    }

    /**
     * Write an audio access unit (raw AAC without ADTS).
     * @param data encoded AAC data (raw, no ADTS header)
     * @param offset offset into data array
     * @param length length of data
     * @param presentationTimeUs monotonic presentation timestamp in microseconds
     * @throws IOException if writing fails
     */
    public synchronized void writeAudio(byte[] data, int offset, int length, long presentationTimeUs) throws IOException {
        if (closed) {
            throw new IOException("Muxer is closed");
        }
        if (clients.isEmpty()) {
            return;
        }

        presentationTimeUs = normalizeTimestamp(presentationTimeUs);
        byte[] pesData = buildAudioPes(data, offset, length, presentationTimeUs);
        
        // Packetize into TS packets
        List<byte[]> tsPackets = packetizePes(pesData, AUDIO_PID, false, presentationTimeUs);
        audioContinuity = (audioContinuity + tsPackets.size()) & 0x0F;

        // Broadcast to all clients
        broadcast(tsPackets);
    }

    /**
     * Close the muxer and disconnect all clients.
     */
    public synchronized void close() {
        closed = true;
        for (Client c : clients) {
            try {
                c.out.close();
            } catch (IOException ignored) {
            }
        }
        clients.clear();
    }

    // ==================== PAT/PMT Construction ====================

    private byte[] buildPatPacket() {
        byte[] packet = new byte[TS_PACKET_SIZE];
        int pos = 0;

        // TS header
        packet[pos++] = TS_SYNC_BYTE;                    // sync byte
        packet[pos++] = 0x40;                            // payload_unit_start=1, PID high 5 bits
        packet[pos++] = 0x00;                            // PID low 8 bits (PAT PID = 0x0000)
        packet[pos++] = (byte) (0x10 | (patContinuity & 0x0F));   // CC=0

        // Pointer field
        packet[pos++] = 0x00;  // pointer_field = 0

        // PAT section
        packet[pos++] = 0x00;  // table_id
        // section_syntax_indicator=1, section_length = 13 bytes
        packet[pos++] = (byte) 0xB0;
        packet[pos++] = 0x0D;  // section_length = 13
        packet[pos++] = 0x00;  // transport_stream_id high
        packet[pos++] = 0x01;  // transport_stream_id low
        packet[pos++] = (byte) 0xC1;  // reserved + version_number + current_next_indicator
        packet[pos++] = 0x00;  // section_number
        packet[pos++] = 0x00;  // last_section_number

        // Program 1 -> PMT PID 0x1000
        packet[pos++] = 0x00;  // program_number high
        packet[pos++] = 0x01;  // program_number low
        packet[pos++] = (byte) 0xE1;  // reserved + PMT PID high 5 bits
        packet[pos++] = 0x00;  // PMT PID low 8 bits (0x1000)

        // CRC32
        int crc = computeCrc32(packet, 5, pos - 5);
        packet[pos++] = (byte) ((crc >> 24) & 0xFF);
        packet[pos++] = (byte) ((crc >> 16) & 0xFF);
        packet[pos++] = (byte) ((crc >> 8) & 0xFF);
        packet[pos++] = (byte) (crc & 0xFF);

        // Stuffing
        while (pos < TS_PACKET_SIZE) {
            packet[pos++] = (byte) 0xFF;
        }

        return packet;
    }

    private byte[] buildPmtPacket() {
        byte[] packet = new byte[TS_PACKET_SIZE];
        int pos = 0;

        // TS header
        packet[pos++] = TS_SYNC_BYTE;                    // sync byte
        packet[pos++] = (byte) (0x40 | ((PMT_PID >> 8) & 0x1F));
        packet[pos++] = (byte) (PMT_PID & 0xFF);         // PID low 8 bits (PMT PID = 0x1000)
        packet[pos++] = (byte) (0x10 | (pmtContinuity & 0x0F));   // CC=0

        // Pointer field
        packet[pos++] = 0x00;  // pointer_field = 0

        // PMT section
        packet[pos++] = 0x02;  // table_id
        // section length: 9 fixed bytes + 5 per stream + 4 CRC bytes.
        packet[pos++] = (byte) 0xB0;
        packet[pos++] = (byte) (withAudio ? 23 : 18);
        packet[pos++] = 0x00;  // program_number high
        packet[pos++] = 0x01;  // program_number low
        packet[pos++] = (byte) 0xC1;  // reserved + version_number + current_next_indicator
        packet[pos++] = 0x00;  // section_number
        packet[pos++] = 0x00;  // last_section_number
        packet[pos++] = (byte) 0xE1;  // reserved + PCR PID high 5 bits
        packet[pos++] = (byte) PCR_PID;  // PCR PID low 8 bits (video PID)
        packet[pos++] = (byte) 0xF0;  // reserved + program_info_length high
        packet[pos++] = 0x00;  // program_info_length low (no descriptors)

        // Video stream (HEVC)
        packet[pos++] = STREAM_TYPE_HEVC;  // stream_type = 0x24 (HEVC)
        packet[pos++] = (byte) 0xE1;       // reserved + elementary_PID high 5 bits
        packet[pos++] = (byte) VIDEO_PID;  // elementary_PID low 8 bits (0x101)
        packet[pos++] = (byte) 0xF0;       // reserved + ES_info_length high
        packet[pos++] = 0x00;              // ES_info_length low (no descriptors)

        if (withAudio) {
            packet[pos++] = STREAM_TYPE_AAC;
            packet[pos++] = (byte) 0xE1;
            packet[pos++] = (byte) AUDIO_PID;
            packet[pos++] = (byte) 0xF0;
            packet[pos++] = 0x00;
        }

        // CRC32
        int crc = computeCrc32(packet, 5, pos - 5);
        packet[pos++] = (byte) ((crc >> 24) & 0xFF);
        packet[pos++] = (byte) ((crc >> 16) & 0xFF);
        packet[pos++] = (byte) ((crc >> 8) & 0xFF);
        packet[pos++] = (byte) (crc & 0xFF);

        // Stuffing
        while (pos < TS_PACKET_SIZE) {
            packet[pos++] = (byte) 0xFF;
        }

        return packet;
    }

    // ==================== PES Construction ====================

    private byte[] buildVideoPes(byte[] data, int offset, int length, long ptsUs) {
        return buildPes(data, offset, length, ptsUs, PES_VIDEO_STREAM_ID, true);
    }

    private byte[] buildAudioPes(byte[] data, int offset, int length, long ptsUs) {
        return buildPes(data, offset, length, ptsUs, PES_AUDIO_STREAM_ID, false);
    }

    private long normalizeTimestamp(long ptsUs) {
        if (timestampOriginUs == Long.MIN_VALUE) timestampOriginUs = ptsUs;
        return Math.max(0, ptsUs - timestampOriginUs + 1000000L);
    }

    private byte[] buildPes(byte[] data, int offset, int length, long ptsUs, int streamId, boolean isVideo) {
        byte[] pesBuffer = new byte[length + 40];
        int pos = 0;

        // PES start code prefix
        pesBuffer[pos++] = 0x00;
        pesBuffer[pos++] = 0x00;
        pesBuffer[pos++] = 0x01;
        
        // Stream ID
        pesBuffer[pos++] = (byte) streamId;

        // PES header extension (5 bytes: flags + PTS)
        int headerDataLen = 5;
        
        // Bytes after PES_packet_length: 3 flag/header bytes + PTS + payload.
        int pesPacketLength = 3 + headerDataLen + length;
        if (pesPacketLength > 65535) {
            // For video, we can use 0 to indicate unbounded
            pesPacketLength = 0;
        }

        pesBuffer[pos++] = (byte) ((pesPacketLength >> 8) & 0xFF);
        pesBuffer[pos++] = (byte) (pesPacketLength & 0xFF);

        // PES extension flags
        // '10' + PES_scrambling_control(00) + PES_priority(0) + data_alignment_indicator(0)
        // + copyright(0) + original_or_copy(0) + PTS_DTS_flags(10) + ESCR(0) + ES_rate(0)
        // + DSM_trick_mode(0) + additional_copy_info(0) + PES_CRC(0) + PES_extension(0)
        pesBuffer[pos++] = (byte) 0x80;  // '10' binary, no scrambling
        pesBuffer[pos++] = (byte) 0x80;  // PTS_DTS_flags = '10' (PTS only)
        pesBuffer[pos++] = 0x05;         // PES_header_data_length = 5

        // Write PTS (5 bytes)
        writePts(pesBuffer, pos, ptsUs);
        pos += 5;

        // Copy payload
        System.arraycopy(data, offset, pesBuffer, pos, length);
        pos += length;

        // Return exact-sized copy
        byte[] result = new byte[pos];
        System.arraycopy(pesBuffer, 0, result, 0, pos);
        return result;
    }

    private void writePts(byte[] buf, int offset, long ptsUs) {
        // Convert microseconds to PTS (90kHz clock)
        long pts = (ptsUs * 9) / 100;
        
        // PTS format: '0010' + PTS[32..30] + marker + PTS[29..15] + marker + PTS[14..0] + marker
        buf[offset] = (byte) (0x21 | ((pts >> 29) & 0x0E));  // '0010' + top 3 bits
        buf[offset + 1] = (byte) ((pts >> 22) & 0xFF);       // next 8 bits
        buf[offset + 2] = (byte) (((pts >> 14) & 0xFE) | 0x01);  // next 7 bits + marker
        buf[offset + 3] = (byte) ((pts >> 7) & 0xFF);        // next 8 bits
        buf[offset + 4] = (byte) (((pts << 1) & 0xFE) | 0x01);   // last 7 bits + marker
    }

    // ==================== TS Packetization ====================

    private List<byte[]> packetizePes(byte[] pesData, int pid, boolean hasPcr, long pcrTimeUs) {
        List<byte[]> packets = new ArrayList<>();
        int offset = 0;
        int remaining = pesData.length;
        boolean firstPacket = true;
        int continuity = (pid == VIDEO_PID) ? videoContinuity : audioContinuity;

        while (remaining > 0) {
            byte[] packet = new byte[TS_PACKET_SIZE];
            int pos = 0;

            // TS header
            packet[pos++] = TS_SYNC_BYTE;
            
            // Transport error indicator (0) + payload unit start indicator + transport priority (0) + PID
            if (firstPacket) {
                packet[pos++] = (byte) (0x40 | ((pid >> 8) & 0x1F));  // PUSI = 1 for first packet
            } else {
                packet[pos++] = (byte) ((pid >> 8) & 0x1F);
            }
            packet[pos++] = (byte) (pid & 0xFF);
            
            // Transport scrambling control (00) + adaptation field control + continuity counter
            if (firstPacket && hasPcr) {
                // Need adaptation field for PCR
                int copyLen = Math.min(remaining, 176);
                int adaptationLen = 183 - copyLen;
                packet[pos++] = (byte) (0x30 | (continuity & 0x0F));
                packet[pos++] = (byte) adaptationLen;
                packet[pos++] = (byte) 0x10;
                writePcr(packet, pos, pcrTimeUs);
                pos += 6;
                while (adaptationLen-- > 7) packet[pos++] = (byte) 0xff;

                System.arraycopy(pesData, offset, packet, pos, copyLen);
                pos += copyLen;
                offset += copyLen;
                remaining -= copyLen;
                
            } else {
                // Check if we need adaptation field for stuffing
                int payloadSpace = TS_PACKET_SIZE - 4;
                
                if (remaining < payloadSpace) {
                    // Need stuffing via adaptation field
                    int adaptationLen = 183 - remaining;
                    packet[pos++] = (byte) (0x30 | (continuity & 0x0F));
                    packet[pos++] = (byte) adaptationLen;
                    if (adaptationLen > 0) {
                        packet[pos++] = 0x00; // no adaptation flags
                        for (int i = 1; i < adaptationLen; i++) {
                            packet[pos++] = (byte) 0xff;
                        }
                    }

                    // Copy remaining payload
                    System.arraycopy(pesData, offset, packet, pos, remaining);
                    pos += remaining;
                    remaining = 0;
                    
                } else {
                    // Full payload, no adaptation
                    packet[pos++] = (byte) (0x10 | (continuity & 0x0F));  // payload only
                    System.arraycopy(pesData, offset, packet, pos, payloadSpace);
                    pos += payloadSpace;
                    offset += payloadSpace;
                    remaining -= payloadSpace;
                }
            }

            continuity = (continuity + 1) & 0x0F;
            firstPacket = false;
            packets.add(packet);
        }

        return packets;
    }

    private void writePcr(byte[] buf, int offset, long pcrTimeUs) {
        // Convert microseconds to PCR (27MHz clock, but stored as 90kHz + 27MHz extension)
        long pcrBase = (pcrTimeUs * 9) / 100;  // 90kHz base
        long pcrExt = (pcrTimeUs * 27) % 300;  // 27MHz extension (0-299)
        
        // PCR format: PCR_base(33 bits) + reserved(6 bits) + PCR_ext(9 bits)
        // Total 48 bits = 6 bytes
        buf[offset] = (byte) ((pcrBase >> 25) & 0xFF);
        buf[offset + 1] = (byte) ((pcrBase >> 17) & 0xFF);
        buf[offset + 2] = (byte) ((pcrBase >> 9) & 0xFF);
        buf[offset + 3] = (byte) ((pcrBase >> 1) & 0xFF);
        buf[offset + 4] = (byte) (((pcrBase & 0x01) << 7) | 0x7E | ((pcrExt >> 8) & 0x01));
        buf[offset + 5] = (byte) (pcrExt & 0xff);
    }

    // ==================== Broadcasting ====================

    private void broadcastTables() {
        List<Client> failed = new ArrayList<>();
        for (Client c : clients) {
            try {
                c.out.write(patPacket);
                c.out.write(pmtPacket);
                c.out.flush();
            } catch (IOException e) {
                failed.add(c);
            }
        }
        clients.removeAll(failed);
    }

    private void broadcast(List<byte[]> packets) throws IOException {
        if (packets.isEmpty()) return;

        List<Client> toRemove = null;

        for (Client c : clients) {
            try {
                for (byte[] packet : packets) {
                    c.out.write(packet);
                }
                c.out.flush();
            } catch (IOException e) {
                // Client disconnected
                if (toRemove == null) {
                    toRemove = new ArrayList<>();
                }
                toRemove.add(c);
            }
        }

        // Remove disconnected clients
        if (toRemove != null) {
            clients.removeAll(toRemove);
        }
    }

    // ==================== MPEG-2 CRC32 ====================

    private static final int[] CRC32_TABLE = new int[256];
    
    static {
        // Initialize CRC-32 table (IEEE 802.3 / MPEG-2 polynomial: 0x04C11DB7)
        for (int i = 0; i < 256; i++) {
            int crc = i << 24;
            for (int j = 0; j < 8; j++) {
                if ((crc & 0x80000000) != 0) {
                    crc = (crc << 1) ^ 0x04C11DB7;
                } else {
                    crc <<= 1;
                }
            }
            CRC32_TABLE[i] = crc;
        }
    }

    private static int computeCrc32(byte[] data, int offset, int length) {
        int crc = 0xFFFFFFFF;
        for (int i = offset; i < offset + length; i++) {
            int index = ((crc >> 24) ^ (data[i] & 0xFF)) & 0xFF;
            crc = (crc << 8) ^ CRC32_TABLE[index];
        }
        return crc;
    }
}
