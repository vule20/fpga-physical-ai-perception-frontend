import contextlib
import io
import json
import socket
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
PATHS = [str(ROOT / "hw" / "bd" / "zcu216_dma_loopback"), str(ROOT / "tools")]
with patch.object(sys, "path", [*PATHS, *sys.path]):
    import replay_ctl
    import replay_driver as replay
    import replay_protocol as protocol
    import replay_server


class Registers:
    def __init__(self):
        self.values = {}

    def write(self, offset, value):
        self.values[offset] = value

    def read(self, offset):
        return self.values.get(offset, 0)


def make_driver():
    """A real ReplayDriver over simulated MMIO and DMA."""
    route = Registers()
    route.read = Mock(return_value=0)
    receive_channel = Mock()

    def receive_transfer(buffer, *, nbytes):
        receive_channel.transferred = nbytes

    receive_channel.transfer.side_effect = receive_transfer
    overlay = SimpleNamespace(
        replay_regs=Registers(), replay_route=route, resize=Mock(),
        dma=SimpleNamespace(sendchannel=Mock(), recvchannel=receive_channel))
    return replay.ReplayDriver(overlay, (bytes(replay.INPUT_BYTES),) * 2,
                               bytearray(replay.INPUT_BYTES), bytearray(replay.INPUT_BYTES))


START = [(replay.MODE, 3), (replay.FRAME_COUNT, 3), (replay.RATE_FPS, 100), (replay.RUN, 1)]


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.driver = make_driver()
        self.service = replay_server.ReplayService(self.driver)
        self.next_id = 0

    def send(self, opcode, records, *, request_id=None, block=1, **fields):
        self.next_id += 1
        request = protocol.pack(opcode, self.next_id if request_id is None else request_id,
                                block, records, **fields)
        return self.service.handle(request, ("peer", 1))

    def status(self, *args, **kwargs):
        return protocol.HEADER.unpack_from(self.send(*args, **kwargs))[5]

    def test_documented_bytes(self):
        request = bytes.fromhex("4645 01 01 78563412 01 00 0100 0000 0000 00000000")
        reply = bytes.fromhex("4645 01 81 78563412 01 00 0100 0000 0000 01000000")
        self.assertEqual(self.service.handle(request, ("peer", 1)), reply)

    def test_errors_apply_nothing(self):
        before = self.driver.read_registers()
        write = protocol.WRITE
        cases = [
            (protocol.BAD_REQUEST, (write, [])),
            (protocol.BAD_REQUEST, (3, START)),
            (protocol.BAD_REQUEST, (write, [(replay.RUN, 1), (replay.RUN, 1)])),
            (protocol.BAD_REQUEST, (write, [(replay.RUN, 0), (replay.MODE, 1)])),
            (protocol.UNKNOWN_REGISTER, (write, [(replay.MODE, 1), (0x24, 1)])),
            (protocol.READ_ONLY, (write, [(replay.MODE, 1), (replay.ERRORS, 0)])),
            (protocol.BAD_VALUE, (write, [(replay.MODE, 4)])),
            (protocol.BAD_VALUE, (write, [(replay.MODE, 1), (replay.RATE_FPS, 0)])),
            (protocol.BAD_VALUE, (write, [(replay.RUN, 1)])),
        ]
        for expected, args in cases:
            with self.subTest(args=args):
                self.assertEqual(self.status(*args), expected)
        self.assertEqual(self.status(write, START, block=2), protocol.UNKNOWN_BLOCK)
        self.assertEqual(self.status(write, START, version=2), protocol.UNSUPPORTED_VERSION)
        truncated = protocol.pack(write, 99, 1, START)[:-1]
        self.assertEqual(self.service.handle(truncated, ("peer", 1))[9], protocol.BAD_REQUEST)
        self.assertEqual(self.driver.read_registers(), before)

    def test_foreign_datagrams_are_ignored(self):
        reply = protocol.pack(protocol.READ | protocol.REPLY, 1, 1)
        for datagram in (b"", b"FE", b"x" * 20, reply):
            self.assertIsNone(self.service.handle(datagram, ("peer", 1)))

    def test_stored_settings_busy_stop_and_fault(self):
        settings = [(replay.MODE, 2), (replay.FRAME_COUNT, 2), (replay.RATE_FPS, 7)]
        self.assertEqual(self.status(protocol.WRITE, settings), protocol.OK)
        self.assertEqual(self.status(protocol.WRITE, [(replay.RUN, 1)]), protocol.OK)
        values = self.driver.read_registers()
        self.assertEqual([values[o] for o, _ in settings], [2, 2, 7])
        self.assertEqual(self.status(protocol.WRITE, settings), protocol.BUSY)
        self.assertEqual(self.status(protocol.WRITE, [(replay.RUN, 0)]), protocol.OK)
        self.assertEqual(self.driver.snapshot().state, replay.IDLE)
        self.driver.regs.write(replay.STATUS, replay.FAULT)
        self.assertEqual(self.status(protocol.WRITE, settings), protocol.FAULTED)
        self.assertEqual(self.status(protocol.WRITE, [(replay.RUN, 0)]), protocol.OK)
        self.assertEqual(self.driver.snapshot().state, replay.FAULT)

    def test_retransmitted_start_is_applied_once(self):
        with patch.object(self.driver, "start", wraps=self.driver.start) as start:
            first = self.send(protocol.WRITE, START, request_id=7)
            self.assertEqual(self.send(protocol.WRITE, START, request_id=7), first)
        start.assert_called_once()


class ServiceTests(unittest.TestCase):
    """The CLI against the server loop over a real loopback socket."""

    def setUp(self):
        self.driver = make_driver()
        self.frames = []
        wait = patch.object(replay, "wait_for_transfer")
        self.wait = wait.start()
        self.addCleanup(wait.stop)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        self.addCleanup(sock.close)
        self.port = sock.getsockname()[1]
        stop = threading.Event()
        thread = threading.Thread(target=replay_server.serve, args=(
            sock, replay_server.ReplayService(self.driver), stop.is_set,
            lambda index, output: self.frames.append((index, len(output)))))
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop.set)

    def ctl(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = replay_ctl.main(["--host", "127.0.0.1", "--port", str(self.port), *args])
        return code, json.loads(out.getvalue()) if code == 0 else err.getvalue()

    def wait_for_state(self, state):
        for _ in range(500):
            code, result = self.ctl("status")
            self.assertEqual(code, 0, result)
            if result["state"] == state:
                return result
            threading.Event().wait(0.01)
        self.fail(f"replay did not become {state}")

    def test_version_and_bypass_run_counters_match_frames(self):
        self.assertEqual(self.ctl("version"),
                         (0, {"protocol_version": 1, "register_version": 1}))
        code, result = self.ctl("start", "--frames", "3", "--rate", "100", "--loop", "--bypass")
        self.assertEqual(code, 0, result)
        result = self.wait_for_state("idle")
        self.assertEqual((result["mode"], result["loop"]), ("bypass", True))
        self.assertEqual((result["frames_in"], result["frames_out"], result["errors"]), (3, 3, 0))
        self.assertEqual(self.frames, [(i, replay.INPUT_BYTES) for i in (0, 1, 0)])

    def test_stop_and_busy(self):
        run = ("start", "--frames", "1000", "--rate", "100", "--loop")
        self.assertEqual(self.ctl(*run)[1]["state"], "active")
        code, message = self.ctl(*run)
        self.assertEqual(code, 1)
        self.assertIn("active", message)
        stopped = self.ctl("stop")[1]
        self.assertEqual(stopped["state"], "idle")
        self.assertEqual(stopped["frames_out"], len(self.frames))
        self.assertEqual(self.ctl("status")[1], stopped)

    def test_dma_fault_is_reported_and_server_keeps_serving(self):
        self.wait.side_effect = TimeoutError("DMA timed out")
        with patch.object(replay, "reset_dma"), self.assertLogs("replay_server", "ERROR"):
            self.assertEqual(self.ctl("start", "--frames", "1")[0], 0)
            result = self.wait_for_state("fault")
        self.assertEqual((result["frames_in"], result["frames_out"], result["errors"]), (1, 0, 1))
        self.assertEqual(self.ctl("start", "--frames", "1")[0], 1)


class ClientTests(unittest.TestCase):
    def test_lost_reply_resends_the_same_datagram(self):
        service = replay_server.ReplayService(make_driver())
        sent = []
        sock = Mock()
        sock.send.side_effect = sent.append

        def receive(size):
            if len(sent) < 2:
                raise socket.timeout
            return service.handle(sent[-1], ("peer", 1))

        sock.recv.side_effect = receive
        values = replay_ctl.transact(sock, protocol.READ, [(replay.VERSION, 0)])
        self.assertEqual(values, {replay.VERSION: 1})
        self.assertEqual(sent[0], sent[1])


if __name__ == "__main__":
    unittest.main()
