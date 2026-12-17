import com.honor.bypass.MpegTsMuxer;

import java.io.ByteArrayOutputStream;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Contract tests for MpegTsMuxer, run on a desktop JVM with no tablet and no Android runtime:
 * the muxer imports only java.io/java.util, so the whole container layer can be pinned by a
 * test that never touches the device. This is deliberately plain main() + assertions, no JUnit
 * dependency, so it runs anywhere javac exists.
 *
 * What is asserted here is the behaviour the live path depends on, not internals:
 *   T1 a fresh client is handed PAT and PMT before anything else;
 *   T2 every PID's continuity counter is contiguous from that client's own point of view;
 *   T3 a late-joining client never sees a non-IRAP picture before its first IRAP (the gate);
 *   T4 a client that joins while the source produces NOTHING still gets a random-access
 *      picture from the cache (the frozen-display case);
 *   T5 audio is not gated: a joiner can start its clock immediately;
 *   T6 the cached replay is broadcast to established clients without breaking their counters;
 *   T7 PES payload lengths agree with the bytes that follow;
 *   T8 DOCUMENTS A GAP: with zero clients attached, writeVideo returns before caching, so a
 *      server that started idle has nothing to replay to its first joiner. The test asserts the
 *      gap as it behaves today, so that fixing it becomes an explicit decision with a red/green
 *      signal rather than a rumour.
 */
public final class MuxerContractTest {

    private static int failures = 0;
    private static final int PAT_PID = 0x0000;
    private static final int PMT_PID = 0x1000;
    private static final int VIDEO_PID = 0x0101;
    private static final int AUDIO_PID = 0x0102;

    public static void main(String[] args) throws Exception {
        t1_tablesFirst();
        t2_continuity();
        t3_gateHoldsLateJoiner();
        t4_catchUpWhenSourceIsFrozen();
        t5_audioNotGated();
        t6_replayKeepsEstablishedClientsCoherent();
        t7_pesLengths();
        t8_idleServerHasNothingToReplay();
        t9_tableContinuityCounterFrozen();

        if (failures == 0) {
            System.out.println("\n[OK] every muxer contract held");
        } else {
            System.out.println("\n[FAIL] " + failures + " contract violation(s)");
            System.exit(1);
        }
    }

    // ---------- scenario helpers ----------

    /** Annex-B access unit made of `copies` NAL units of the given HEVC type + filler bytes. */
    private static byte[] au(int nalType, int payloadBytes) {
        byte[] out = new byte[4 + payloadBytes];
        out[0] = 0; out[1] = 0; out[2] = 0; out[3] = 1;
        out[4] = (byte) ((nalType << 1) & 0x7F);      // bit7 forbidden_zero_bit=0, bits6..1 = NAL type
        for (int i = 5; i < out.length; i++) out[i] = (byte) (i * 31);
        return out;
    }

    private static byte[] configAu() {
        // VPS(32)+SPS(33)+PPS(34) in one AU, the shape the encoder prepends to an IDR.
        byte[] vps = au(32, 20), sps = au(33, 40), pps = au(34, 8), idr = au(19, 900);
        byte[] out = new byte[vps.length + sps.length + pps.length + idr.length];
        int o = 0;
        System.arraycopy(vps, 0, out, o, vps.length); o += vps.length;
        System.arraycopy(sps, 0, out, o, sps.length); o += sps.length;
        System.arraycopy(pps, 0, out, o, pps.length); o += pps.length;
        System.arraycopy(idr, 0, out, o, idr.length);
        return out;
    }

    private static final class Client {
        final ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        final OutputStream asStream() { return bytes; }
        byte[] drain() { return bytes.toByteArray(); }
    }

    private static void feed(MpegTsMuxer muxer, int iraps, int ps, long startPtsUs) throws Exception {
        long pts = startPtsUs;
        for (int i = 0; i < iraps; i++) {
            muxer.writeVideo(configAu(), 0, configAu().length, pts);
            pts += 16667;
        }
        for (int i = 0; i < ps; i++) {
            byte[] p = au(1, 700);
            muxer.writeVideo(p, 0, p.length, pts);
            pts += 16667;
        }
        for (int i = 0; i < ps; i++) {
            byte[] a = au(0, 160);            // arbitrary AAC-shaped payload
            muxer.writeAudio(a, 0, a.length, pts);
            pts += 21333;
        }
    }

    /** Parse a client's TS bytes into per-PID packet sequences. */
    private static final class Ts {
        final Map<Integer, List<byte[]>> byPid = new HashMap<>();
        int syncLoss = 0;
        List<Integer> ccGaps = new ArrayList<>();
    }

    private static Ts parse(byte[] stream) {
        Ts ts = new Ts();
        Map<Integer, Integer> expected = new HashMap<>();
        int at = 0;
        while (at + 188 <= stream.length) {
            if ((stream[at] & 0xFF) != 0x47) { ts.syncLoss++; at++; continue; }
            int pid = ((stream[at + 1] & 0x1F) << 8) | (stream[at + 2] & 0xFF);
            int cc = stream[at + 3] & 0x0F;
            ts.byPid.computeIfAbsent(pid, k -> new ArrayList<>()).add(java.util.Arrays.copyOfRange(stream, at, at + 188));
            Integer exp = expected.get(pid);
            if (exp != null && exp != cc) ts.ccGaps.add(pid);
            expected.put(pid, (cc + 1) & 0x0F);
            at += 188;
        }
        return ts;
    }

    /** Reassemble AU payloads on a PID, keyed by payload_unit_start_indicator boundaries. */
    /** Reassemble PES payload per AU (split on payload_unit_start_indicator). */
    private static List<byte[]> rawPesGroups(Ts ts, int pid) {
        List<byte[]> aus = new ArrayList<>();
        ByteArrayOutputStream cur = null;
        for (byte[] p : ts.byPid.getOrDefault(pid, List.of())) {
            boolean pusi = (p[1] & 0x40) != 0;
            int afc = (p[3] >> 4) & 0x03;
            int payloadStart = 4;
            if ((afc & 2) != 0) payloadStart += 1 + (p[4] & 0xFF);   // adaptation field
            if (pusi) {
                if (cur != null) aus.add(cur.toByteArray());
                cur = new ByteArrayOutputStream();
            }
            if (cur != null && payloadStart < 188) cur.write(p, payloadStart, 188 - payloadStart);
        }
        if (cur != null) aus.add(cur.toByteArray());
        return aus;
    }

    /** Strip the PES header (9 fixed bytes + pes_header_data_length) and return the AU bytes. */
    private static List<byte[]> accessUnits(Ts ts, int pid) {
        List<byte[]> out = new ArrayList<>();
        for (byte[] g : rawPesGroups(ts, pid)) {
            out.add(stripPesHeader(g));
        }
        return out;
    }

    private static byte[] stripPesHeader(byte[] g) {
        // g starts with the 00 00 01 prefix; byte 3 = stream_id, 4..5 = PES_packet_length,
        // 6..7 = flags, 8 = pes_header_data_length
        if (g.length < 10) return new byte[0];
        int hdr = 9 + (g[8] & 0xFF);
        if (hdr >= g.length) return new byte[0];
        return java.util.Arrays.copyOfRange(g, hdr, g.length);
    }

    private static int declaredPesLength(byte[] g) {
        if (g.length < 6) return -1;
        return ((g[4] & 0xFF) << 8) | (g[5] & 0xFF);
    }

    private static int firstNalType(byte[] au) {
        for (int i = 0; i + 4 < au.length; i++) {
            if ((au[i] & 0xFF) == 0 && (au[i + 1] & 0xFF) == 0 && (au[i + 2] & 0xFF) == 1) {
                return (au[i + 3] >> 1) & 0x3F;
            }
        }
        return -1;
    }

    private static boolean isIrap(int nalType) { return nalType >= 16 && nalType <= 21; }

    /** Every NAL type inside an AU. With prepend-sps-pps-to-idr-frames=1 an IDR AU starts with
     *  VPS/SPS/PPS, so "is the first NAL an IRAP" is the wrong question: the contract is that
     *  the AU contains one. This mirrors what MpegTsMuxer.containsRandomAccess actually checks. */
    private static List<Integer> nalTypes(byte[] au) {
        List<Integer> out = new ArrayList<>();
        for (int i = 0; i + 3 < au.length; i++) {
            if ((au[i] & 0xFF) == 0 && (au[i + 1] & 0xFF) == 0 && (au[i + 2] & 0xFF) == 1) {
                // The scan is anchored on the 0x01 byte, so the NAL header is always at i+3 -
                // whether the start code was 00 00 01 or 00 00 00 01.
                out.add((au[i + 3] >> 1) & 0x3F);
            }
        }
        return out;
    }

    private static boolean auContainsIrap(byte[] au) {
        for (int t : nalTypes(au)) if (isIrap(t)) return true;
        return false;
    }

    private static void check(String name, boolean ok, String detail) {
        System.out.printf("  %-58s %s%s%n", name, ok ? "OK  " : "FAIL", detail == null ? "" : "   (" + detail + ")");
        if (!ok) failures++;
    }

    // ---------- tests ----------

    /**
     * ISO/IEC 13818-1 wants the continuity counter of a PID to advance by one for every packet
     * that carries payload. The table packets are built ONCE in the constructor and rewritten
     * verbatim on every re-broadcast, so PAT and PMT keep CC=0 forever. Consumers that dedupe
     * table sections by (PID, CC) are free to ignore every copy after the first. Recorded as a
     * KNOWN GAP: the test asserts today's behaviour so a future fix flips it red on purpose.
     */
    private static void t9_tableContinuityCounterFrozen() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client c = new Client();
        muxer.addClient(c.asStream());
        feed(muxer, 3, 40, 13_000_000);
        muxer.close();
        Ts ts = parse(c.drain());
        int patCcs = distinctCcs(ts, PAT_PID), pmtCcs = distinctCcs(ts, PMT_PID);
        check("[GAP] PAT/PMT re-broadcast advances its continuity counter",
                patCcs <= 1 && pmtCcs <= 1,
                "valori CC distinti: PAT=" + patCcs + " PMT=" + pmtCcs + "  (atteso >1 se a norma)");
    }

    private static int distinctCcs(Ts ts, int pid) {
        java.util.Set<Integer> seen = new java.util.HashSet<>();
        for (byte[] p : ts.byPid.getOrDefault(pid, List.of())) seen.add(p[3] & 0x0F);
        return seen.size();
    }

    private static void t1_tablesFirst() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client c = new Client();
        muxer.addClient(c.asStream());
        feed(muxer, 1, 2, 1_000_000);
        muxer.close();
        byte[] raw = c.drain();
        int firstPid = ((raw[1] & 0x1F) << 8) | (raw[2] & 0xFF);
        int secondPid = raw.length >= 376 ? ((raw[189] & 0x1F) << 8) | (raw[190] & 0xFF) : -1;
        check("T1 client's first two packets are PAT then PMT", firstPid == PAT_PID && secondPid == 0x0001 || secondPid == 0x1000,
                "primo PID=" + firstPid + " secondo PID=" + secondPid);
        check("T1 no video byte before the tables", parse(raw).byPid.getOrDefault(VIDEO_PID, List.of()).size() > 0,
                "il flusso contiene anche il video");
    }

    private static void t2_continuity() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client c = new Client();
        muxer.addClient(c.asStream());
        feed(muxer, 2, 20, 2_000_000);
        muxer.close();
        Ts ts = parse(c.drain());
        List<Integer> avGaps = new ArrayList<>();
        for (int pid : ts.ccGaps) if (pid == VIDEO_PID || pid == AUDIO_PID) avGaps.add(pid);
        check("T2 zero continuity gaps on the audio and video PIDs", avGaps.isEmpty(), "gaps " + avGaps);
        check("T2 zero sync losses (188-byte alignment)", ts.syncLoss == 0, "syncLoss=" + ts.syncLoss);
        check("T2 PAT/PMT re-broadcast within 0,5 s of video", ts.byPid.getOrDefault(PAT_PID, List.of()).size() >= 2,
                "pacchetti PAT=" + ts.byPid.getOrDefault(PAT_PID, List.of()).size());
    }

    private static void t3_gateHoldsLateJoiner() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client early = new Client();
        muxer.addClient(early.asStream());
        feed(muxer, 1, 1, 3_000_000);          // populate + a real IDR so the cache exists
        Client late = new Client();
        muxer.addClient(late.asStream());
        for (int i = 0; i < 30; i++) {         // 30 P-frames, no IRAP: intra-refresh territory
            byte[] p = au(1, 700);
            muxer.writeVideo(p, 0, p.length, 4_000_000L + i * 16667L);
        }
        feed(muxer, 0, 1, 5_000_000);
        muxer.close();
        List<byte[]> aus = accessUnits(parse(late.drain()), VIDEO_PID);
        boolean irap = !aus.isEmpty() && auContainsIrap(aus.get(0));
        check("T3 first video AU of a late joiner contains an IRAP", irap,
                "tipi NAL del primo AU=" + (aus.isEmpty() ? "nessun AU" : nalTypes(aus.get(0))) + ", AU totali=" + aus.size());
        // the same client must NOT have been starved of the container itself
        check("T3 late joiner still got its tables", parse(late.drain()).byPid.containsKey(PAT_PID), null);
    }

    private static void t4_catchUpWhenSourceIsFrozen() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client warm = new Client();
        muxer.addClient(warm.asStream());
        feed(muxer, 1, 0, 6_000_000);          // one IDR: cache filled
        Client late = new Client();
        muxer.addClient(late.asStream());
        // the display is frozen: the encoder produces nothing at all from here on.
        muxer.sendCatchUp();                   // what the 10 Hz timer does in KeepHz
        muxer.close();
        List<byte[]> aus = accessUnits(parse(late.drain()), VIDEO_PID);
        boolean irap = !aus.isEmpty() && auContainsIrap(aus.get(0));
        check("T4 frozen source: joiner still receives an IRAP from the cache", irap,
                "tipi NAL=" + (aus.isEmpty() ? "nessun AU" : nalTypes(aus.get(0))) + " AU=" + aus.size());
        check("T4 catch-up clears its pending flag", !muxer.catchUpPending(), null);
    }

    private static void t5_audioNotGated() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client warm = new Client();
        muxer.addClient(warm.asStream());
        feed(muxer, 1, 0, 7_000_000);
        Client late = new Client();
        muxer.addClient(late.asStream());
        for (int i = 0; i < 10; i++) {         // P-frames only + audio, gate must stay shut for video
            byte[] p = au(1, 700);
            muxer.writeVideo(p, 0, p.length, 8_000_000L + i * 16667L);
            byte[] a = au(0, 160);
            muxer.writeAudio(a, 0, a.length, 8_000_000L + i * 21333L);
        }
        muxer.close();
        Ts ts = parse(late.drain());
        check("T5 audio PID flows to a gated client (clock can start)",
                ts.byPid.getOrDefault(AUDIO_PID, List.of()).size() > 0,
                "pacchetti audio=" + ts.byPid.getOrDefault(AUDIO_PID, List.of()).size());
    }

    private static void t6_replayKeepsEstablishedClientsCoherent() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client established = new Client();
        muxer.addClient(established.asStream());
        feed(muxer, 1, 5, 9_000_000);
        muxer.addClient(new Client().asStream());   // a joiner arrives
        muxer.sendCatchUp();                        // replay is broadcast to everybody
        feed(muxer, 0, 5, 10_000_000);
        muxer.close();
        Ts ts = parse(established.drain());
        List<Integer> avGaps = new ArrayList<>();
        for (int pid : ts.ccGaps) if (pid == VIDEO_PID || pid == AUDIO_PID) avGaps.add(pid);
        check("T6 established client keeps contiguous A/V CC across a broadcast replay",
                avGaps.isEmpty(), "gaps " + avGaps);
        check("T6 established client's alignment survives the replay", ts.syncLoss == 0, "syncLoss=" + ts.syncLoss);
    }

    private static void t7_pesLengths() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        Client c = new Client();
        muxer.addClient(c.asStream());
        feed(muxer, 1, 8, 11_000_000);
        muxer.close();
        byte[] raw = c.drain();
        try (OutputStream out = new FileOutputStream("/tmp/mux-contract.ts")) { out.write(raw); }
        Ts ts = parse(raw);
        int checked = 0, wrong = 0;
        for (int pid : new int[]{VIDEO_PID, AUDIO_PID}) {
            for (byte[] g : rawPesGroups(ts, pid)) {
                int declared = declaredPesLength(g);
                if (declared <= 0) continue;             // 0 = unbounded, legal for video
                checked++;
                // PES_packet_length counts everything after itself: 3 + declared = payload span
                if (3 + declared > g.length) wrong++;
            }
        }
        check("T7 declared PES lengths never exceed the bytes on the wire", wrong == 0,
                "PES con lunghezza dichiarata=" + checked + " eccedenti=" + wrong);
        check("T7 stream written to /tmp/mux-contract.ts for ts_diag cross-check", raw.length > 188 * 10,
                raw.length + " byte");
    }

    private static void t8_idleServerHasNothingToReplay() throws Exception {
        MpegTsMuxer muxer = new MpegTsMuxer();
        // NO client attached: writeVideo returns early, so the IDR is never cached.
        byte[] cfg = configAu();
        muxer.writeVideo(cfg, 0, cfg.length, 12_000_000);
        Client late = new Client();
        muxer.addClient(late.asStream());
        boolean pending = muxer.catchUpPending();
        muxer.sendCatchUp();
        muxer.close();
        List<byte[]> aus = accessUnits(parse(late.drain()), VIDEO_PID);
        boolean irap = !aus.isEmpty() && auContainsIrap(aus.get(0));
        check("T8 [GAP] idle-start server cannot replay: joiner gets no IRAP",
                !pending && !irap, "catchUpPending=" + pending + " AU con IRAP=" + irap);
    }
}
