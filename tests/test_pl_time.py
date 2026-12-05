"""PL capture times from the driver to the packet header and the host offset tool."""

import contextlib
import csv
import io
import json
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PATHS = [str(ROOT / "hw" / "bd" / "zcu216_dma_loopback"), str(ROOT / "tools"),
         str(ROOT / "host"), str(ROOT / "tests")]
with patch.object(sys, "path", [*PATHS, *sys.path]):
    import clock_offset
    import fe_packet
    import replay_ctl
    import replay_driver as replay
    import replay_protocol as protocol
    import replay_server
    from test_replay_control import make_driver


class Timer:
    """The PL page: a counter at a fixed offset from the host clock."""

    def __init__(self, offset=0, stamps=1):
        self.offset, self.stamps = offset, stamps
        self.count = 0
        self.capture = 5 << 32 | 7
        self._high = {}

    def read(self, register):
        if register == replay.TIME_VERSION:
            return 1
        if register == replay.CAPTURE_COUNT:
            # Each completed frame is seen by one read before and one after.
            self.count += 1
            return (self.count // 2) * self.stamps
        if register in (replay.TIME_LO, replay.CAPTURE_LO):
            value = time.time_ns() + self.offset if register == replay.TIME_LO else self.capture
            self._high[register + 4] = value >> 32
            return value & 0xFFFFFFFF
        return self._high[register]


def timed_driver(timer):
    base = make_driver()
    overlay = type("Overlay", (), {"replay_regs": base.regs, "replay_route": base._switch,
                                   "resize": base._resize, "dma": base._dma})
    return replay.ReplayDriver(overlay, base._frames, base._send, base._receive, timer)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        wait = patch.object(replay, "wait_for_transfer")
        wait.start()
        self.addCleanup(wait.stop)

    def test_capture_time_reaches_the_packet_header(self):
        timer = Timer()
        driver = timed_driver(timer)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1", 0))
            sock.settimeout(5)
            sender = replay_server.FrameSender(sock.getsockname())
            hook = replay_server.stream_frames(sender, driver)
            driver.start(1)
            before = time.time_ns()
            hook(*driver.step())
            packet = fe_packet.parse(sock.recv(2048))
            sender.close()
        self.assertEqual(packet.t_capture, timer.capture)
        # t_emit is on the PL time base, which this timer ties to time_ns().
        self.assertLess(abs(packet.t_emit - before), 1_000_000_000)

    def test_a_missing_stamp_is_a_fault(self):
        driver = timed_driver(Timer(stamps=0))
        driver.start(1)
        with patch.object(replay, "reset_dma"), self.assertRaises(RuntimeError):
            driver.step()
        self.assertEqual(driver.snapshot().state, replay.FAULT)


class TimeBlockTests(unittest.TestCase):
    def serve(self, driver):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        self.addCleanup(sock.close)
        stop = threading.Event()
        thread = threading.Thread(target=replay_server.serve, args=(
            sock, replay_server.ReplayService(driver), stop.is_set))
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop.set)
        return sock.getsockname()[1]

    def test_measured_offset_is_within_the_round_trip(self):
        true_offset = -(10**18)
        port = self.serve(timed_driver(Timer(offset=true_offset + 2**63)))
        with tempfile.TemporaryDirectory() as folder, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            output = Path(folder) / "offsets.csv"
            code = clock_offset.main(["measure", "--host", "127.0.0.1", "--port", str(port),
                                      "--seconds", "0.2", "--interval", "0.02",
                                      "--output", str(output)])
            with output.open(newline="") as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["samples"], len(rows))
        for row in rows:
            error = int(row["offset_ns"]) - (true_offset + 2**63)
            self.assertLess(abs(error), int(row["rtt_ns"]))

    def test_time_block_is_read_only_and_absent_without_a_timer(self):
        def status(driver, opcode):
            request = protocol.pack(opcode, 1, protocol.BLOCK_TIME, [(replay.TIME_LO, 0)])
            return replay_server.ReplayService(driver).handle(request, ("peer", 1))[9]

        self.assertEqual(status(timed_driver(Timer()), protocol.WRITE), protocol.READ_ONLY)
        self.assertEqual(status(make_driver(), protocol.READ), protocol.UNKNOWN_BLOCK)


class LatencyTests(unittest.TestCase):
    def test_latency_removes_offset_and_drift(self):
        start, offset, slope = 1_700_000_000 * 10**9, -(1_699_000_000 * 10**9), -6e-6

        def pl(host):
            return round(host + offset + slope * (host - start))

        with tempfile.TemporaryDirectory() as folder:
            offsets, frames = Path(folder) / "o.csv", Path(folder) / "f.csv"
            times = [start + i * 10**9 for i in range(601)]
            offsets.write_text("host_ns,offset_ns,rtt_ns\n" + "".join(
                f"{t},{pl(t) - t},400000\n" for t in times))
            frames.write_text("t_capture,t_emit,t_receive\n" + "".join(
                f"{pl(t)},{pl(t) + 5_000_000},{t + 20_000_000}\n" for t in times[:-1]))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(clock_offset.main(["latency", str(offsets), str(frames)]), 0)
        result = json.loads(out.getvalue())
        self.assertAlmostEqual(result["capture_to_receive_ms"]["median"], 20, delta=0.001)
        self.assertAlmostEqual(result["capture_to_first_emit_ms"]["median"], 5, delta=0.001)
        self.assertAlmostEqual(result["drift_ppm"], -6, delta=0.01)
        self.assertEqual(result["offset_bound_ms"], 0.2)


if __name__ == "__main__":
    unittest.main()
