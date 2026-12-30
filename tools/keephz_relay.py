#!/usr/bin/env python3
"""KeepHz wireless receiver: tablet -> LAN -> OBS/TikTok Live Studio.

The tablet dials this process and pushes the same MPEG-TS the USB path serves,
so no adb forward is involved in the media path and the cable can go away
mid-game. Everything else is deliberately local: consumers (OBS, TikTok Live
Studio, ffmpeg, a recording) connect to 127.0.0.1 on --local-port, exactly as
they do over USB, so their configuration never has to change between modes.

Standard library only, no third-party packages, no OS-specific calls: the same
file runs on Pop!_OS and Windows 11 (python keephz_relay.py ...).

    python3 tools/keephz_relay.py                      # tablet dials :12348
    python3 tools/keephz_relay.py --record capture.ts   # + keep a TS file

Two source directions are supported.  By default the tablet dials this process
(push mode, the one that survives a tablet reconnecting to another AP), and with
--connect the receiver dials the tablet's listening port instead, which needs no
inbound firewall rule on either Windows or Linux.

TS packets are forwarded as whole 188-byte units. A slow local consumer only
ever loses whole packets from the front of its own queue (deque maxlen), so it
can never be handed a half packet, and it can never stall the tablet: the
tablet's bytes are always drained at wire speed into memory.
"""

import argparse
import collections
import ipaddress
import socket
import traceback
import sys
import threading
import time

TS_PACKET_SIZE = 188
TS_SYNC_BYTE = 0x47
PAT_PID = 0x0000
PMT_PID = 0x1000
VIDEO_PID = 0x0101
AUDIO_PID = 0x0102
PCR_PID = VIDEO_PID
# A local OBS or TikTok Studio reader throttles itself: it drains greedily into
# its own buffer, then stops reading for a moment. Half a second of that used to
# overflow the queue and hand the demuxer a stream with holes punched in it,
# which looks identical to a broken transport. A few seconds of cushion costs
# nothing on the same machine as the consumer.
CONSUMER_QUEUE_PACKETS = 32768     # ~6 MB, about 5 s of video at 10 Mbps
MAX_BURST_BYTES = 256 * TS_PACKET_SIZE


def log(message):
    print(message, flush=True)


def ts_error(message):
    print(message, file=sys.stderr, flush=True)


def pid_of(packet):
    """Decode the 13-bit PID and the payload-unit-start flag."""
    pid = ((packet[1] & 0x1F) << 8) | packet[2]
    pusi = bool(packet[1] & 0x40)
    return pid, pusi


def payload_offset(packet):
    """Where the PES bytes begin inside a TS packet (after header/adaptation)."""
    adaptation_control = (packet[3] >> 4) & 0x03
    offset = 4
    if adaptation_control & 0x02:
        offset += 1 + packet[4]
    return offset


def decode_pts(field):
    return (((field[0] >> 1) & 0x07) << 30) | (((((field[1] << 8) | field[2]) >> 1) & 0x7FFF) << 15) \
        | ((((field[3] << 8) | field[4]) >> 1) & 0x7FFF)


def encode_pts(value):
    v = value & 0x1FFFFFFFF
    return bytes([0x21 | (((v >> 30) & 0x07) << 1),
                  ((v >> 15) >> 7) & 0xFF, ((v >> 15) & 0x7F) << 1,
                  (v >> 7) & 0xFF, (v & 0x7F) << 1 | 1])


def elementary_start(payload):
    """Offset of the first NAL header inside a PES payload, or None."""
    if len(payload) < 10 or payload[:3] != b"\x00\x00\x01":
        return None
    return 9 + payload[8]


def looks_like_parameter_sets(payload):
    """True when a video PES opens with an HEVC VPS/SPS/PPS (the decoder config).

    Careful: the byte after the 3-byte start code of the *PES* is the stream_id
    (0xE0), which happens to decode as NAL type 48. The NAL header only starts
    after the PES_header_data_length, and confusing the two silently disables
    every parameter-set check in this file.
    """
    start = elementary_start(payload)
    if start is None or len(payload) < start + 5:
        return False
    body = payload[start:]
    if body[:4] == b"\x00\x00\x00\x01":
        first = body[4]
    elif body[:3] == b"\x00\x00\x01":
        first = body[3]
    else:
        return False
    return ((first >> 1) & 0x3F) in (32, 33, 34)


def looks_like_random_access(payload):
    """True when the first TS packet of a video PES exposes an HEVC IRAP NAL.

    Joining on an ordinary type-1 trail picture produces the vertical corruption
    pattern seen in ffplay: parameter sets alone cannot reconstruct its missing
    references. The encoder emits a type-19 IDR every two seconds, so a local
    consumer can wait briefly and always begin from a decodable access unit.
    """
    start = elementary_start(payload)
    if start is None:
        return False
    body = payload[start:]
    index = 0
    while index + 4 < len(body):
        if body[index:index + 4] == b"\x00\x00\x00\x01":
            nal = index + 4
            index = nal
        elif body[index:index + 3] == b"\x00\x00\x01":
            nal = index + 3
            index = nal
        else:
            index += 1
            continue
        if nal < len(body) and 16 <= ((body[nal] >> 1) & 0x3F) <= 23:
            return True
    return False


def pcr_of(packet):
    """The 6 PCR bytes of a packet, or None when it carries no PCR."""
    adaptation_control = (packet[3] >> 4) & 0x03
    if not adaptation_control & 0x02 or packet[4] < 7:
        return None
    if not packet[5] & 0x10:
        return None
    return bytes(packet[6:12])


def build_config_packet(payload, continuity, pts_value, reference=None):
    """One TS packet with the cached parameter sets, timestamped just below the
    frame that follows it.

    libavformat probes a stream from its first packets and gives up on video
    whose leading access units carry no parameter sets: it reports "probed
    stream 0 failed" / "unknown codec", and OBS renders black while its audio
    plays. So the config has to lead, not merely arrive within a second.
    Carrying the cached PTS or PCR would drag the timeline backwards, which is
    why both are taken from the frame that follows: the PTS becomes that frame's
    minus one and the PCR is copied verbatim, exactly the pairing the tablet
    itself produces when a client attaches to the muxer.
    """
    pcr = pcr_of(reference) if reference is not None else None
    adapt_len = 183 - len(payload)
    packet = bytearray(TS_PACKET_SIZE)
    packet[0] = 0x47
    packet[1] = 0x40 | (VIDEO_PID >> 8)
    packet[2] = VIDEO_PID & 0xFF
    packet[3] = 0x30 | (continuity & 0x0F)
    packet[4] = adapt_len
    packet[5] = 0x10 if pcr else 0x00
    first_stuff = 12 if pcr else 6
    for i in range(first_stuff, 5 + adapt_len):
        packet[i] = 0xFF
    if pcr:
        packet[6:12] = pcr
    body = bytearray(payload[:9]) + encode_pts(pts_value) + bytearray(payload[14:])
    packet[5 + adapt_len:5 + adapt_len + len(body)] = body
    return bytes(packet)


def carries_pcr(packet, pid):
    """True when this packet carries a PCR (the clock the receiver locks to)."""
    if pid != PCR_PID:
        return False
    adaptation_control = (packet[3] >> 4) & 0x03
    if adaptation_control < 0x02:
        return False
    adaptation_length = packet[4]
    if adaptation_length < 1 or 5 + adaptation_length > len(packet):
        return False
    # Flags byte, MSB first: discontinuity, random_access, ESI_priority, PCR_flag.
    return bool(packet[5] & 0x10)


STAT_KEYS = ("packets", "bytes", "video_packets", "audio_packets",
             "frames", "pcr", "dropped")


def packet_rate_counter():
    return dict((key, 0) for key in STAT_KEYS)


def video_pes_payload(packets):
    """Reassemble one video PES payload from its TS packets for NAL inspection."""
    payload = bytearray()
    for packet in packets:
        pid, _ = pid_of(packet)
        if pid == VIDEO_PID:
            offset = payload_offset(packet)
            if offset < len(packet):
                payload.extend(packet[offset:])
    return bytes(payload)


class Consumer:
    """One local TCP client (or recording) fed from a drop-oldest queue."""

    def __init__(self, sock, label, record_path=None, relay=None):
        self.sock = sock
        self.label = label
        self.record_path = record_path
        self.relay = relay
        self.queue = collections.deque(maxlen=CONSUMER_QUEUE_PACKETS)
        self.wake = threading.Event()
        self.alive = True
        # A late consumer must not begin from an inter-predicted picture: even
        # with VPS/SPS/PPS injected, its missing references render as persistent
        # vertical corruption. Wait for a real HEVC random-access access unit.
        self.awaiting_unit_start = True
        self.pending_join = []
        self.stats = packet_rate_counter()
        self.thread = threading.Thread(target=self._run, name="relay-" + label, daemon=True)

    def offer(self, packets):
        """Queue a run of whole TS packets, one lock for the whole chunk.

        Doing this per packet (append + Event.set) costs more Python than the
        12k packets/s of an 18 Mbps stream can afford, which showed up as
        thousands of dropped packets for an innocent local consumer.
        """
        if not self.alive or not packets:
            return
        if self.awaiting_unit_start:
            aligned = []
            for index, packet in enumerate(packets):
                pid, pusi = pid_of(packet)
                if pusi and pid == VIDEO_PID:
                    # A large VPS/SPS can push the IDR NAL beyond the first
                    # 188-byte TS packet (especially at 1280x800). Inspect the
                    # complete previous PES when the next video PUSI closes it.
                    if self.pending_join:
                        whole_payload = video_pes_payload(self.pending_join)
                        if looks_like_random_access(whole_payload):
                            self.awaiting_unit_start = False
                            first = self.pending_join[0]
                            if self.relay is not None and self.relay.config_payload is not None \
                                    and not looks_like_parameter_sets(whole_payload):
                                offset = payload_offset(first)
                                field = first[offset + 9:offset + 14]
                                if len(field) == 5:
                                    ahead = decode_pts(field) - 1
                                    continuity = (first[3] & 0x0F) - 1
                                    aligned.append(build_config_packet(
                                        self.relay.config_payload, continuity, ahead))
                            aligned.extend(self.pending_join)
                            aligned.extend(packets[index:])
                            self.pending_join = []
                            break
                        self.stats["dropped"] += len(self.pending_join)
                    self.pending_join = [packet]
                elif self.pending_join:
                    self.pending_join.append(packet)
            packets = aligned
            if not packets:
                return
        room = self.queue.maxlen - len(self.queue)
        if room < len(packets):
            # deque(maxlen) discards from the left on extend; count it explicitly.
            self.stats["dropped"] += len(packets) - room
        self.queue.extend(packets)
        self.wake.set()

    def _run(self):
        batch = bytearray()
        sink = None
        if self.record_path:
            try:
                sink = open(self.record_path, "wb", buffering=1024 * 1024)
            except OSError as exc:
                ts_error("[!] cannot write %s: %s" % (self.record_path, exc))
                self.alive = False
                return
        try:
            while self.alive:
                self.wake.wait(0.25)
                self.wake.clear()
                if not self.queue:
                    continue
                batch.clear()
                while self.queue and len(batch) < MAX_BURST_BYTES:
                    batch += self.queue.popleft()
                if sink is not None:
                    sink.write(batch)
                    continue
                self.sock.sendall(batch)
        except OSError as exc:
            if self.alive:
                log("[!] %s went away: %s" % (self.label, exc))
        finally:
            self.alive = False
            if sink is not None:
                sink.flush()
                sink.close()
                log("[+] recorded -> %s" % self.record_path)
            try:
                if self.sock is not None:
                    self.sock.close()
            except OSError:
                pass


class Relay:
    def __init__(self, args):
        self.args = args
        self.consumers = []
        self.lock = threading.Lock()
        self.source_packets = packet_rate_counter()
        self.last_pat = None
        self.last_pmt = None
        # The parameter sets, as PES bytes without their TS wrapper. The tablet
        # re-broadcasts them once a second (intra-refresh never repeats them on
        # its own), so this is at most one second out of date and gets a fresh
        # timestamp whenever it is handed to a joining client.
        self.config_payload = None
        self.source_generation = 0
        self.source_client = None
        self.source_server = None
        self.failed = False
        self.resync_pending = False
        self.stop = threading.Event()

    # ---- consumers -----------------------------------------------------
    def add_consumer(self, consumer):
        with self.lock:
            # Tables only, and only for live clients. The parameter sets are not
            # prefilled here: they belong to an older access unit, and splicing
            # them in front of the live tail either corrupts that AU or drags its
            # PTS a second into the past. The tablet re-broadcasts VPS/SPS/PPS
            # into the stream once a second, which the client receives in order.
            consumer.queue.clear()
            if self.last_pat is not None and consumer.record_path is None:
                consumer.queue.extend((self.last_pat, self.last_pmt))
                consumer.wake.set()
            self.consumers.append(consumer)
            consumer.thread.start()

    def remove_dead_consumers(self):
        with self.lock:
            dead = [c for c in self.consumers if not c.alive]
            for c in dead:
                self.consumers.remove(c)
                log("[*] %s disconnected (kept %d)" % (c.label, len(self.consumers)))
            return len(dead)

    def fan_out(self, packet):
        """Bookkeep one packet for the stats and remember the tables."""
        pid, pusi = pid_of(packet)
        stats = self.source_packets
        stats["packets"] += 1
        stats["bytes"] += TS_PACKET_SIZE
        if pid == PAT_PID:
            self.last_pat = packet
        elif pid == PMT_PID:
            self.last_pmt = packet
        elif pid == VIDEO_PID:
            stats["video_packets"] += 1
            if pusi:
                stats["frames"] += 1
                payload = packet[payload_offset(packet):]
                if len(payload) <= 180 and looks_like_parameter_sets(payload):
                    self.config_payload = bytes(payload)
            if carries_pcr(packet, pid):
                stats["pcr"] += 1
        elif pid == AUDIO_PID:
            stats["audio_packets"] += 1

    def publish(self, packets):
        """Hand a chunk of whole packets to every consumer (single lock each)."""
        with self.lock:
            targets = list(self.consumers)
        if not all(c.alive for c in targets):
            # Here and not only in report(): with --stats 0 that thread never runs.
            self.remove_dead_consumers()
        for consumer in targets:
            consumer.offer(packets)

    # ---- local server (OBS / recorder facing) --------------------------
    def serve_local(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind(("127.0.0.1", self.args.local_port))
        except OSError as exc:
            # Without this port nobody can watch: say why and stop, instead of receiving for no one.
            ts_error("[!] port %d on this PC is taken (%s). Stop the USB version, run "
                     "'adb forward --remove tcp:%d', or choose another --local-port."
                     % (self.args.local_port, exc.strerror, self.args.local_port))
            server.close()
            self.failed = True
            self.stop.set()
            self.close_sources()
            return
        server.listen(8)
        log("[+] Local A/V endpoint for OBS/TikTok on 127.0.0.1:%d (mpegts)"
            % self.args.local_port)
        while not self.stop.is_set():
            try:
                client, peer = server.accept()
            except OSError:
                break
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 2 * 1024 * 1024)
            label = "client@%s:%d" % peer
            # One hostile or half-open client must never take the endpoint down:
            # OBS is the only thing that talks to this port, and if it dies the
            # user sees a black source with a healthy-looking [wifi] line.
            try:
                log("[+] %s connected" % label)
                self.add_consumer(Consumer(client, label, relay=self))
            except Exception:
                traceback.print_exc()
                try:
                    client.close()
                except OSError:
                    pass
        server.close()

    # ---- dialed source (zero firewall rules: outbound is never blocked) --
    def dial_sources(self):
        host, _, port = self.args.connect.rpartition(":")
        port = int(port)
        log("[*] Dialling the tablet at %s:%d ..." % (host, port))
        while not self.stop.is_set():
            try:
                client = socket.create_connection((host, port), timeout=3)
            except OSError as exc:
                log("[*] tablet not reachable yet: %s" % exc)
                self.stop.wait(1.0)
                continue
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
            self.source_client = client
            self.source_generation += 1
            # Blocking read on this thread until the link dies, then re-dial:
            # the engine keeps serving, so a Wi-Fi drop needs no restart.
            self.read_source(client, (host, port), self.source_generation)
            self.stop.wait(0.5)

    def close_sources(self):
        """Wake up whoever is blocked waiting for the tablet, old link included."""
        for sock in (self.source_client, self.source_server):
            if sock is None:
                continue
            for call in (lambda s=sock: s.shutdown(socket.SHUT_RDWR), sock.close):
                try:
                    call()
                except OSError:
                    pass

    def allowed(self, ip):
        """An exact address, a network such as 192.0.2.0/24, or whole leading numbers such as 192.0.2."""
        rules = [r.strip() for r in self.args.allow_ip.split(",") if r.strip()]
        if not rules:
            return True
        for rule in rules:
            if "/" in rule:
                if ipaddress.ip_address(ip) in ipaddress.ip_network(rule, strict=False):
                    return True
            elif ip == rule or ip.startswith(rule.rstrip(".") + "."):
                return True
        return False

    # ---- inbound wireless source ---------------------------------------
    def accept_sources(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((self.args.listen_host, self.args.listen_port))
        server.listen(1)
        log("[*] Waiting for the tablet to dial %s:%d ..."
            % (self.args.listen_host or "0.0.0.0", self.args.listen_port))
        self.source_server = server
        if not self.args.allow_ip.strip():
            log("[!] Any device on this network can connect, and the video is not encrypted. "
                "Use --allow-ip with the tablet's address on a network you share.")
        while not self.stop.is_set():
            try:
                client, peer = server.accept()
            except OSError:
                break
            if not self.allowed(peer[0]):
                ts_error("[!] rejected tablet at %s (not in --allow-ip)" % peer[0])
                client.close()
                continue
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
            # The tablet dialled again: the old link may be half-open and must not add its last packets to the new one.
            previous, self.source_client = self.source_client, client
            self.source_generation += 1
            generation = self.source_generation
            if previous is not None:
                try:
                    previous.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            threading.Thread(target=self.read_source, args=(client, peer, generation),
                             name="relay-source", daemon=True).start()
        server.close()

    def read_source(self, client, peer, generation):
        log("[+] Tablet connected from %s:%d" % peer)
        buffered = bytearray()
        # Fresh counters per link: the report() pass has to know the totals
        # restarted, otherwise its first delta after a re-dial is negative.
        for key in STAT_KEYS:
            self.source_packets[key] = 0
        self.resync_pending = True
        try:
            while not self.stop.is_set() and generation == self.source_generation:
                chunk = client.recv(64 * 1024)
                if not chunk or generation != self.source_generation:
                    break
                buffered += chunk
                if buffered[0] != TS_SYNC_BYTE:
                    sync = buffered.find(b"\x47")
                    if sync < 0:
                        del buffered[:max(0, len(buffered) - TS_PACKET_SIZE)]
                        continue
                    if sync > 0:
                        del buffered[:sync]
                        self.source_packets["dropped"] += 1
                run = []
                while len(buffered) >= TS_PACKET_SIZE:
                    if buffered[0] != TS_SYNC_BYTE:
                        sync = buffered.find(b"\x47", 1)
                        if sync < 0:
                            del buffered[:]
                            break
                        del buffered[:sync]
                        self.source_packets["dropped"] += 1
                        continue
                    packet = bytes(buffered[:TS_PACKET_SIZE])
                    del buffered[:TS_PACKET_SIZE]
                    if generation != self.source_generation:
                        break  # dialled again while this chunk was being read
                    self.fan_out(packet)
                    run.append(packet)
                if run and generation == self.source_generation:
                    self.publish(run)
        except OSError as exc:
            if not self.stop.is_set():
                log("[!] tablet link ended: %s" % exc)
        finally:
            try:
                client.close()
            except OSError:
                pass
        if generation == self.source_generation:
            log("[*] Tablet link closed; waiting for the next dial.")

    # ---- stats ---------------------------------------------------------
    def report(self):
        previous = packet_rate_counter()
        while not self.stop.wait(self.args.stats):
            with self.lock:
                consumers = list(self.consumers)
            stats = self.source_packets
            elapsed = self.args.stats
            if self.resync_pending:
                # A tablet re-dial reset the counters: re-baseline instead of
                # publishing a nonsense negative rate for one interval.
                previous = dict(stats)
                self.resync_pending = False
                continue
            delta = {k: stats[k] - previous[k] for k in stats}
            previous = dict(stats)
            mbit = delta["bytes"] * 8.0 / 1_000_000.0 / elapsed
            fps = delta["frames"] / float(elapsed)
            audio_kbps = delta["audio_packets"] * TS_PACKET_SIZE * 8.0 / 1000.0 / elapsed
            consumers_desc = ", ".join(
                "%s%s" % (c.label, " drop=%d" % c.stats["dropped"] if c.stats["dropped"] else "")
                for c in consumers) or "none"
            log("[wifi] %.2f Mbps | %.1f fps video | %.0f kbps audio | pcr=%d | "
                "tablets=%d drops=%d | consumers: %s"
                % (mbit, fps, audio_kbps, delta["pcr"], self.source_generation,
                   delta["dropped"], consumers_desc))
            self.remove_dead_consumers()

    def run(self):
        if self.args.record:
            # A recording is just another consumer, so it cannot fork the
            # stream logic or block the live path.
            recorder = Consumer(None, "record", record_path=self.args.record, relay=self)
            recorder.sock = None
            self.add_consumer(recorder)
            log("[*] Recording to %s" % self.args.record)
        if self.args.stats > 0:
            threading.Thread(target=self.report, name="relay-stats", daemon=True).start()
        threading.Thread(target=self.serve_local, name="relay-local", daemon=True).start()
        if self.args.connect:
            self.dial_sources()
        else:
            self.accept_sources()


def main():
    parser = argparse.ArgumentParser(
        description="Receive the KeepHz MPEG-TS over Wi-Fi and re-serve it locally.")
    parser.add_argument("--listen-host", default="0.0.0.0",
                        help="bind address for the inbound tablet connection")
    parser.add_argument("--listen-port", type=int, default=12348,
                        help="TCP port the tablet dials (default 12348)")
    parser.add_argument("--local-port", type=int, default=12347,
                        help="localhost TCP port OBS/TikTok connect to (default 12347, "
                             "same as the USB path so no source has to be reconfigured)")
    parser.add_argument("--record", metavar="FILE", default=None,
                        help="also write the received transport stream to FILE")
    parser.add_argument("--connect", metavar="HOST:PORT", default=None,
                        help="dial the tablet instead of waiting for it to dial you "
                             "(example: --connect 192.0.2.10:12347); no inbound firewall "
                             "rule is needed on this PC, at the cost of knowing the tablet IP")
    parser.add_argument("--allow-ip", default="",
                        help="comma separated addresses to accept: exact, a network or "
                             "leading numbers (192.0.2.10, 192.0.2.0/24, 192.0.2.; "
                             "empty allows any host)")
    parser.add_argument("--stats", type=float, default=2.0,
                        help="seconds between stat lines (0 disables)")
    args = parser.parse_args()

    try:
        for rule in args.allow_ip.split(","):
            rule = rule.strip()
            if "/" in rule:
                ipaddress.ip_network(rule, strict=False)
            elif rule:
                # Leading numbers are fine (192.0.2.): fill the missing ones to check the rest.
                parts = rule.rstrip(".").split(".")
                try:
                    ipaddress.IPv4Address(".".join(parts + ["0"] * (4 - len(parts))))
                except ValueError:
                    raise ValueError("%r is not an IPv4 address" % rule) from None
    except ValueError as exc:
        ts_error("[!] --allow-ip: %s" % exc)
        return 2
    if args.listen_port == args.local_port:
        ts_error("[!] --listen-port and --local-port must differ")
        return 2

    relay = Relay(args)
    try:
        relay.run()
    except KeyboardInterrupt:
        log("[*] stopping")
        relay.stop.set()
    return 2 if relay.failed else 0


if __name__ == "__main__":
    sys.exit(main())
