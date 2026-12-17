#!/usr/bin/env python3
"""Measure real A/V sync of the KeepHz unified MPEG-TS stream.

Three modes, because *how* you measure matters as much as what you measure:

    ./tools/avsync_probe.py [port] [seconds]        live socket measurement
    ./tools/avsync_probe.py --file dump.ts          offline analysis of a dump
    ./tools/avsync_probe.py 12347 10 --dump t.ts    dump, then analyse the dump

The live mode pairs samples by stream order and keeps per-packet work minimal,
but a Python reader still cannot chase ~12k TS packets/s indefinitely: once it
falls behind, the socket backs up and *arrival* timestamps start telling you a
growing A/V drift that the pipeline never had.  That trap produced a false
+48 ms/s reading on a healthy stream.  The authoritative numbers therefore come
from --dump/--file, where the PTS relationship is read from recorded bytes with
no real-time pressure at all.

A positive offset means the audio sample is later (in device time) than the
video frame it was muxed next to, i.e. audio plays late.  Both tracks are
stamped from CLOCK_MONOTONIC by the engine, so a correct pipeline shows an
offset inside roughly one frame period and no drift.
"""
import argparse
import bisect
import socket
import sys
import time

VIDEO_PID, AUDIO_PID, PAT_PID, PMT_PID = 0x101, 0x102, 0x000, 0x1000
PACKET_SIZE = 188
SYNC_BYTE = 0x47


def decode_pts(raw):
    """ISO/IEC 13818-1 33-bit PTS: '0011' + [32..30] + 1 + [29..15] + 1 + [14..0] + 1."""
    high = (raw[0] >> 1) & 0x07
    middle = ((raw[1] << 8) | raw[2]) >> 1
    low = ((raw[3] << 8) | raw[4]) >> 1
    return (high << 30) | (middle << 15) | low


def decode_pcr(raw):
    base = ((raw[0] << 25) | (raw[1] << 17) | (raw[2] << 9) | (raw[3] << 1)
            | ((raw[4] >> 7) & 1))
    extension = ((raw[4] & 0x03) << 14) | (raw[5] >> 1)
    return (base + extension / 300.0) / 90000.0


class Stats:
    def __init__(self):
        self.video = []          # PTS seconds, in stream order
        self.audio = []
        self.pcr = []
        self.arrival = []        # wall clock of each video PES (live mode only)
        self.cc_errors = {VIDEO_PID: 0, AUDIO_PID: 0}
        self.seen_cc = {}
        self.resyncs = 0
        self.packets = 0
        self.max_arrival_gap = 0.0


def feed(stats, data, wall):
    """Consume a whole-packet-aligned TS chunk; self-resyncing on bad sync."""
    view = data
    start = 0
    limit = len(view) - PACKET_SIZE + 1
    while start < limit:
        if view[start] != SYNC_BYTE:
            fixed = bytes(view[start:]).find(b"\x47")
            stats.resyncs += 1
            if fixed < 0:
                return
            start += fixed
            if start >= limit:
                return
        packet = view[start:start + PACKET_SIZE]
        start += PACKET_SIZE
        stats.packets += 1
        pid = ((packet[1] & 0x1F) << 8) | packet[2]
        pusi = bool(packet[1] & 0x40)
        adaptation = (packet[3] >> 4) & 0x03
        counter = packet[3] & 0x0F
        if pid in stats.cc_errors:
            previous = stats.seen_cc.get(pid)
            if previous is not None and counter != (previous + 1) & 0x0F:
                stats.cc_errors[pid] += 1
            stats.seen_cc[pid] = counter
        offset = 4
        if adaptation & 0x02:
            length = packet[4]
            if length and packet[5] & 0x10:
                stats.pcr.append(decode_pcr(packet[6:12]))
            offset += 1 + length
        if not adaptation & 0x01 or not pusi or pid not in (VIDEO_PID, AUDIO_PID):
            continue
        if header_matches(packet, offset):
            stamp = decode_pts(packet[offset + 9:offset + 14]) / 90000.0
            if pid == VIDEO_PID:
                stats.video.append(stamp)
                if wall is not None:
                    if stats.arrival:
                        stats.max_arrival_gap = max(stats.max_arrival_gap,
                                                    wall - stats.arrival[-1])
                    stats.arrival.append(wall)
            else:
                stats.audio.append(stamp)


def header_matches(packet, offset):
    """PES start code plus the mandatory '10' prefix bits of the PTS field."""
    if offset + 14 > len(packet):
        return False
    if packet[offset] or packet[offset + 1] or packet[offset + 2] != 1:
        return False
    # PTS_DTS_flags (bits 7-6 of the second flags byte) must promise a PTS.
    return (packet[offset + 7] & 0xC0) in (0x80, 0xC0)


def read_socket(port, seconds, dump_path=None):
    stats = Stats()
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(2)
    sink = open(dump_path, "wb") if dump_path else None
    buffer = b""
    deadline = time.time() + seconds
    try:
        while time.time() < deadline:
            try:
                chunk = sock.recv(262144)
            except socket.timeout:
                continue
            if not chunk:
                break
            wall = time.time()
            if sink:
                sink.write(chunk)
            buffer += chunk
            usable = len(buffer) - len(buffer) % PACKET_SIZE
            if usable >= PACKET_SIZE:
                feed(stats, buffer[:usable], wall)
                buffer = buffer[usable:]
    finally:
        sock.close()
        if sink:
            sink.close()
    return stats


def read_file(path):
    stats = Stats()
    leftover = b""
    with open(path, "rb") as source:
        while True:
            chunk = source.read(1 << 20)
            if not chunk:
                break
            data = leftover + chunk
            usable = len(data) - len(data) % PACKET_SIZE
            feed(stats, data[:usable], None)
            # Chunk boundaries are not packet boundaries: carry the tail over.
            leftover = data[usable:]
    return stats


def report(stats, source_label, arrival_based=False):
    print("source            : %s" % source_label)
    print("packets           : %d" % stats.packets)
    print("video PES         : %d" % len(stats.video))
    print("audio PES         : %d" % len(stats.audio))
    print("PCR packets       : %d" % len(stats.pcr))
    print("continuity errors : video=%d audio=%d"
          % (stats.cc_errors[VIDEO_PID], stats.cc_errors[AUDIO_PID]))
    print("resyncs           : %d" % stats.resyncs)
    if len(stats.video) < 5 or len(stats.audio) < 5:
        print("!! one of the elementary streams is missing")
        return 1

    span = stats.video[-1] - stats.video[0]
    print("video PTS span    : %.2f s -> %.1f FPS encoded" % (span, len(stats.video) / span))
    audio_span = stats.audio[-1] - stats.audio[0]
    print("audio PTS span    : %.2f s -> %.1f AAC frames/s, %.1f ms each"
          % (audio_span, len(stats.audio) / audio_span, audio_span * 1000.0 / len(stats.audio)))
    if arrival_based and len(stats.arrival) > 5:
        delivered = stats.arrival[-1] - stats.arrival[0]
        ratio = span / delivered
        print("delivery          : %.1f FPS over %.2f s wall (%.3fx PTS/wall, max gap %.0f ms)"
              % (len(stats.video) / delivered, delivered, ratio, stats.max_arrival_gap * 1000))
        if ratio < 0.97:
            print("   ^ reader fell behind; trust the --dump/--file pass instead")

    # Pair by stream order: for each audio PES the nearest video frame in the
    # same multiplexed timeline.  This is what a decoder aligns, and no amount
    # of reader lag or TCP jitter can bias it.
    stamps = sorted(stats.video)
    deltas = []
    for stamp in stats.audio:
        index = bisect.bisect_left(stamps, stamp)
        candidates = [j for j in (index - 1, index) if 0 <= j < len(stamps)]
        if not candidates:
            continue
        best = min(candidates, key=lambda j: abs(stamps[j] - stamp))
        deltas.append(stamp - stamps[best])
    if not deltas:
        print("!! no overlapping A/V samples to pair")
        return 1
    ordered = sorted(deltas)
    n = len(ordered)
    print("A/V PTS offset    : median %+.1f ms   p5 %+.1f ms   p95 %+.1f ms"
          % (ordered[n // 2] * 1000, ordered[int(n * .05)] * 1000,
             ordered[min(n - 1, int(n * .95))] * 1000))
    third = max(1, n // 3)
    head = sum(ordered[:third]) / third
    tail = sum(ordered[-third:]) / third
    print("offset across win : %+.1f ms -> %+.1f ms  (%.1f ms/s of paired-sample skew)"
          % (head * 1000, tail * 1000, (tail - head) * 1000 / max(span, 1e-6)))
    if stats.pcr:
        pcr_span = stats.pcr[-1] - stats.pcr[0]
        print("PCR               : %d packets over %.2f s (%.1f/s)"
              % (len(stats.pcr), pcr_span, len(stats.pcr) / pcr_span))
    return 0


def main():
    parser = argparse.ArgumentParser(description="KeepHz A/V sync probe")
    parser.add_argument("port", nargs="?", type=int, default=12347)
    parser.add_argument("seconds", nargs="?", type=float, default=8)
    parser.add_argument("--file", metavar="TS", help="analyse a dumped transport stream")
    parser.add_argument("--dump", metavar="TS", help="also write the received bytes to TS")
    args = parser.parse_args()

    if args.file:
        return report(read_file(args.file), "file://%s" % args.file)

    stats = read_socket(args.port, args.seconds, args.dump)
    label = "tcp://127.0.0.1:%d for %.0f s" % (args.port, args.seconds)
    if args.dump:
        label += " (dumped to %s)" % args.dump
    result = report(stats, label, arrival_based=True)
    if args.dump:
        print("\n--- authoritative pass over the dump (no reader pressure) ---")
        result = report(read_file(args.dump), "file://%s" % args.dump)
    return result


if __name__ == "__main__":
    sys.exit(main())
