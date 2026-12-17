#!/usr/bin/env python3
"""MPEG-TS decoder-entry diagnostics, the tool that found the wireless bug.

Built while chasing "audio plays, video is black" through the wireless relay.
Every subcommand answers one question that had to be answered by hand during
that investigation, so the next session can re-run the evidence in one line
instead of rebuilding the analysis.

    ./tools/ts_diag.py head FILE.ts              first packets, PID/CC/PES shape
    ./tools/ts_diag.py nals FILE.ts              NAL histogram of the video PID
    ./tools/ts_diag.py audit FILE.ts             PES length + continuity accounting
    ./tools/ts_diag.py probe FILE.ts             what libavformat says, and why
    ./tools/ts_diag.py bisect BAD.ts GOOD.ts     first packet that breaks the probe
    ./tools/ts_diag.py live HOST:PORT [BYTES]    dump a live socket to a file

`bisect` is the one that localised the remaining bug: it splices the first K
packets of the bad stream onto the good stream and binary searches the smallest
K at which ffprobe stops recognising the video. Framing was clean long before
that, which is why the answer had to come from a splice rather than from an
inspection of headers.
"""

import subprocess
import sys

TS_PACKET_SIZE = 188
PAT_PID = 0x000
PMT_PID = 0x1000
VIDEO_PID = 0x101
AUDIO_PID = 0x102
NAMES = {PAT_PID: "PAT", PMT_PID: "PMT", VIDEO_PID: "VID", AUDIO_PID: "AUD", 0x1FFF: "NULL"}
PARAMETER_SETS = (32, 33, 34)


def packets(data):
    index = 0
    while index + TS_PACKET_SIZE <= len(data):
        if data[index] != 0x47:
            index += 1
            continue
        yield index, data[index:index + TS_PACKET_SIZE]
        index += TS_PACKET_SIZE


def info(packet):
    pid = ((packet[1] & 0x1F) << 8) | packet[2]
    pusi = bool(packet[1] & 0x40)
    control = (packet[3] >> 4) & 0x03
    offset = 4
    adapt_len = 0
    if control & 0x02:
        adapt_len = packet[4]
        offset += 1 + adapt_len
    flags = packet[5] if control & 0x02 else 0
    return {"pid": pid, "pusi": pusi, "control": control, "offset": offset,
            "adapt_len": adapt_len, "cc": packet[3] & 0x0F, "adapt_flags": flags,
            "pes": packet[offset:]}


def pes_payload(packet):
    """ES bytes of a PES packet, or None when the packet carries no PES start."""
    body = info(packet)["pes"]
    if len(body) < 10 or body[:3] != b"\x00\x00\x01":
        return None
    return body[9 + body[8]:]


def nal_types(es):
    out = []
    index = 0
    while True:
        at = es.find(b"\x00\x00\x01", index)
        if at < 0:
            break
        # The PES start code uses the same prefix; its fourth byte is a
        # stream_id (0xC0..0xEF), which decodes as NAL 48..71 and is not video.
        header = es[at + 3]
        kind = (header >> 1) & 0x3F
        if header != 0xE0 or at:
            out.append(kind)
        index = at + 3
    return out


def cmd_head(path, count=10):
    data = open(path, "rb").read()
    for number, (offset, packet) in enumerate(packets(data)):
        if number >= count:
            break
        row = info(packet)
        pes = row["pes"]
        declared = ((pes[4] << 8) | pes[5]) - 3 - pes[8] if len(pes) > 9 and pes[:3] == b"\x00\x00\x01" else None
        print(" %5d @%7d %-4s pusi=%d afc=%d cc=%2d adapt=%3d flags=0x%02x %s es=%s"
              % (number, offset, NAMES.get(row["pid"], "%04x" % row["pid"]), int(row["pusi"]),
                 row["control"], row["cc"], row["adapt_len"], row["adapt_flags"],
                 pes[:8].hex(" "), declared))


def cmd_nals(path):
    data = open(path, "rb").read()
    es = bytearray()
    for _, packet in packets(data):
        row = info(packet)
        if row["pid"] == VIDEO_PID and row["control"] & 0x01:
            payload = pes_payload(packet)
            if payload:
                es += payload
    kinds = {}
    for kind in nal_types(bytes(es)):
        kinds[kind] = kinds.get(kind, 0) + 1
    print("video ES %d B | NAL types %s" % (len(es), dict(sorted(kinds.items()))))
    print("parameter sets present: %s" % all(k in kinds for k in PARAMETER_SETS))
    for kind in sorted(PARAMETER_SETS + (19, 20, 21, 1, 0)):
        if kind in kinds:
            print("  NAL %-2d x%-4d first at ES byte %d" % (kind, kinds[kind], bytes(es).find(
                bytes([0x00, 0x00, 0x00, 0x01, (kind << 1) & 0xFE]))))


def cmd_audit(path):
    """Reproduce libavformat's own accounting: does every PES deliver what it declared?"""
    data = open(path, "rb").read()
    for pid, label in ((VIDEO_PID, "video"), (AUDIO_PID, "audio")):
        expected = None
        got = 0
        units = bad = 0
        last_cc = None
        gaps = 0
        for _, packet in packets(data):
            row = info(packet)
            if row["pid"] != pid or not row["control"] & 0x01:
                continue
            if last_cc is not None and ((row["cc"] - last_cc) & 0x0F) != 1:
                gaps += 1
            last_cc = row["cc"]
            body = row["pes"]
            if row["pusi"] and len(body) > 9 and body[:3] == b"\x00\x00\x01":
                if expected is not None:
                    units += 1
                    if got != expected:
                        bad += 1
                length = (body[4] << 8) | body[5]
                expected = (length - 3 - body[8]) if length else None
                got = len(body) - 9 - body[8]
            elif expected is not None:
                got += len(body)
        print("%-5s PES analizzati %4d | lunghezza errata %4d | buchi di continuity %d"
              % (label, units, bad, gaps))
    print("pacchetti totali %d, fuori sincrono %d" % (len(data) // TS_PACKET_SIZE,
                                                      sum(1 for i in range(len(data))
                                                          if data[i:i + TS_PACKET_SIZE + 1][:1] != b"\x47"
                                                          and i % TS_PACKET_SIZE == 0) // 1))


def cmd_probe(path):
    """What libavformat thinks of the file, with the reason when it refuses."""
    proc = subprocess.run(["ffprobe", "-v", "debug", "-show_entries", "stream=codec_name,width,height",
                           "-of", "csv", path], capture_output=True, text=True)
    keep = ("Probe with size", "probed stream", "detected", "mismatch", "corrupt",
            "Could not find codec", "discontinuity", "stream,")
    for line in (proc.stderr + proc.stdout).splitlines():
        if any(word in line for word in keep):
            print(line.split("] ", 1)[-1] if "] " in line else line)


def cmd_bisect(bad_path, good_path, step_report=True):
    bad = open(bad_path, "rb").read()
    good = open(good_path, "rb").read()
    common = min(len(bad), len(good)) // TS_PACKET_SIZE

    def probes(k):
        open("/tmp/ts_diag_splice.ts", "wb").write(bad[:k * TS_PACKET_SIZE] + good[k * TS_PACKET_SIZE:])
        proc = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                               "-of", "csv=p=0", "/tmp/ts_diag_splice.ts"], capture_output=True, text=True)
        return "hevc" in proc.stdout

    if not probes(2):
        print("il blocco iniziale del file cattivo bastona gia' da solo: il difetto e' nella testata")
        return
    low, high = 2, common
    while high - low > 4:
        middle = (low + high) // 2
        if probes(middle):
            low = middle
        else:
            high = middle
    print("soglia: con i primi %d pacchetti (%d B) il probe passa, con %d fallisce"
          % (low, low * TS_PACKET_SIZE, high))
    print("-> esaminare i pacchetti da %d a %d del file cattivo:" % (low, high))
    cmd_head(bad_path, high + 2)


def cmd_live(target, amount=2_000_000):
    host, _, port = target.rpartition(":")
    path = "/tmp/ts_diag_live.ts"
    proc = subprocess.run(["bash", "-c",
                           "exec 3<>/dev/tcp/%s/%s; head -c %d <&3 > %s" % (host, port, amount, path)],
                          timeout=120)
    print("[*] %s -> %s (%d byte)" % (target, path, proc.returncode if proc.returncode else __import__("os").path.getsize(path)))
    return path


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    command = argv[1]
    if command == "live":
        argv = ["x", "head", cmd_live(argv[2], int(argv[3]) if len(argv) > 3 else 2_000_000)]
    path = argv[2]
    if command == "head":
        cmd_head(path, int(argv[3]) if len(argv) > 3 else 10)
    elif command == "nals":
        cmd_nals(path)
    elif command == "audit":
        cmd_audit(path)
    elif command == "probe":
        cmd_probe(path)
    elif command == "bisect":
        cmd_bisect(path, argv[3])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
