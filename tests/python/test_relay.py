"""The Wi-Fi relay: who may connect, a busy local port, and a tablet that dials again."""
from argparse import Namespace
import socket
import threading
import time

import pytest

from tools import keephz_relay as relay_module
from tools.keephz_relay import Relay


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def make(**changes):
    values = dict(listen_host='127.0.0.1', listen_port=free_port(), local_port=free_port(),
                  record=None, connect=None, allow_ip='', stats=0)
    values.update(changes)
    return Relay(Namespace(**values))


@pytest.mark.parametrize('rule, ip, expected', [
    ('', '10.0.0.9', True),
    ('192.0.2.1', '192.0.2.1', True),
    ('192.0.2.1', '192.0.2.10', False),
    ('192.0.2.', '192.0.2.77', True),
    ('192.0.2', '192.0.2.77', True),
    ('192.0.2', '192.0.20.7', False),
    ('192.0.2.0/28', '192.0.2.15', True),
    ('192.0.2.0/28', '192.0.2.16', False),
    ('198.51.100.4, 192.0.2.1', '192.0.2.1', True),
])
def test_allow_ip(rule, ip, expected):
    assert make(allow_ip=rule).allowed(ip) is expected


def test_busy_local_port_stops_the_relay_and_says_why(capsys):
    with socket.socket() as taken:
        taken.bind(('127.0.0.1', 0))
        taken.listen()
        relay = make(local_port=taken.getsockname()[1])
        runner = threading.Thread(target=relay.run, daemon=True)
        runner.start()
        runner.join(5)
        assert not runner.is_alive()
    assert relay.failed
    out = capsys.readouterr()
    assert '--local-port' in out.out + out.err


def test_a_new_dial_closes_the_old_link():
    relay = make()
    seen = []
    relay.publish = seen.extend
    threading.Thread(target=relay.accept_sources, daemon=True).start()
    address = ('127.0.0.1', relay.args.listen_port)

    def dial():
        for _ in range(50):
            try:
                return socket.create_connection(address, timeout=2)
            except OSError:
                time.sleep(.02)
        raise AssertionError('relay not listening')

    def packet(mark):
        return b'\x47\x1f\xff\x10' + bytes([mark]) * (relay_module.TS_PACKET_SIZE - 4)

    def wait_for(mark):
        for _ in range(100):
            if any(p[4] == mark for p in list(seen)):
                return True
            time.sleep(.02)
        return False

    old = dial()
    old.sendall(packet(1))
    assert wait_for(1)
    new = dial()
    new.sendall(packet(2))
    assert wait_for(2)
    try:
        old.sendall(packet(3))
        assert old.recv(1) == b''  # the relay hung up on the old link
    except (ConnectionResetError, BrokenPipeError):
        pass
    time.sleep(.1)
    assert not any(p[4] == 3 for p in seen)
    relay.stop.set()
    relay.close_sources()
    new.close()


def test_dead_consumers_leave_even_without_stats(tmp_path):
    relay = make(stats=0)
    dead = relay_module.Consumer(None, 'record', record_path=str(tmp_path / 'missing' / 'x.ts'), relay=relay)
    relay.add_consumer(dead)
    dead.thread.join(5)
    assert not dead.alive
    relay.publish([b'\x47' + bytes(relay_module.TS_PACKET_SIZE - 1)])
    assert relay.consumers == []


def test_a_chunk_already_read_from_the_old_link_is_not_published():
    relay = make()
    relay.source_generation = 1
    published = []
    relay.publish = published.extend
    packet = b'\x47\x1f\xff\x10' + bytes(relay_module.TS_PACKET_SIZE - 4)
    real, count = relay.fan_out, []

    def fan_out(p):  # the tablet dials again after the second packet of the chunk
        real(p)
        count.append(p)
        if len(count) == 2:
            relay.source_generation = 2
    relay.fan_out = fan_out
    ours, theirs = socket.socketpair()
    theirs.sendall(packet * 5)
    theirs.close()
    relay.read_source(ours, ('127.0.0.1', 1), 1)
    assert len(count) == 2
    assert published == []


@pytest.mark.parametrize('rule, ok', [
    ('192.0.2.300', False), ('192.168.1.2.3', False), ('tablet', False),
    ('192.0.2.', True), ('192.0.2', True), ('192.0.2.1, 198.51.100.0/24', True),
])
def test_a_mistyped_allow_ip_is_refused_at_start(rule, ok, monkeypatch, capsys):
    monkeypatch.setattr(relay_module.sys, 'argv', ['relay', '--allow-ip', rule])
    monkeypatch.setattr(Relay, 'run', lambda self: None)
    assert relay_module.main() == (0 if ok else 2)
    assert ('--allow-ip' in ''.join(capsys.readouterr())) is not ok
