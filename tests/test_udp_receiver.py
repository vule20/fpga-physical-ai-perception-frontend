import contextlib
import csv
import io
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PATHS = [str(ROOT / "host"), str(ROOT / "tools"), str(ROOT / "hw" / "bd" / "zcu216_dma_loopback")]
with patch.object(sys, "path", [*PATHS, *sys.path]):
    import fe_packet
    import fe_receive
    import frame_sender
    from fe_reassembly import WINDOW, Reassembler
    import packet_generator


MESSAGE = bytes(range(25))  # three fragments of 10, the last one short


def packets(seq, message=MESSAGE, stream_id=1):
    return list(fe_packet.fragment(
        message, msg_type=fe_packet.FRAME, stream_id=stream_id, seq=seq,
        t_capture=1000 + seq, clock=lambda: 2000, payload_size=10))


def run(datagrams):
    assembler = Reassembler()
    done = [m for m in map(assembler.add, datagrams) if m is not None]
    assembler.flush()
    return done, assembler


class PacketTests(unittest.TestCase):
    def test_documented_bytes(self):
        datagram = next(fe_packet.fragment(
            b"\xaa", msg_type=fe_packet.FRAME, stream_id=2, seq=3, t_capture=4,
            clock=lambda: 5))
        self.assertEqual(datagram, bytes.fromhex(
            "4644 01 03 0200 03000000 0400000000000000 0500000000000000 0000 0100 0100 aa"))

    def test_rejects_malformed_datagrams(self):
        good = packets(0)[0]
        for bad in (b"", good[:31], good[:-1], good + b"x", b"XX" + good[2:],
                    good[:2] + b"\x02" + good[3:]):
            self.assertIsNone(fe_packet.parse(bad))


class ReassemblyTests(unittest.TestCase):
    def test_short_last_fragment(self):
        done, assembler = run(packets(0))
        self.assertEqual([len(fe_packet.parse(p).payload) for p in packets(0)], [10, 10, 5])
        self.assertEqual(done[0].data, MESSAGE)
        self.assertEqual(assembler.stats()[1].messages_complete, 1)

    def test_out_of_order_within_and_across_messages(self):
        a, b = packets(0), packets(1)
        done, assembler = run([a[2], b[0], a[0], a[1], b[1], b[2]])
        self.assertEqual([(m.seq, m.data) for m in done], [(0, MESSAGE), (1, MESSAGE)])
        stats = assembler.stats()[1]
        self.assertEqual(stats.reordered, 2)
        self.assertEqual((stats.messages_incomplete, stats.packets_lost), (0, 0))

    def test_one_dropped_fragment_and_one_missing_message(self):
        stream = [p for seq in (0, 1, 3, 4, 5, 6, 7, 8) for p in packets(seq)]
        del stream[4]  # fragment 1 of message 1; message 2 is never sent
        done, assembler = run(stream)
        self.assertEqual([m.seq for m in done], [0, 3, 4, 5, 6, 7, 8])
        stats = assembler.stats()[1]
        self.assertEqual((stats.messages_incomplete, stats.packets_lost,
                          stats.messages_missing), (1, 1, 1))

    def test_duplicates_and_late_fragments(self):
        first = packets(0)
        later = [p for seq in range(1, WINDOW + 1) for p in packets(seq)]
        done, assembler = run([first[0], first[0], first[1], *later, first[2], later[0]])
        stats = assembler.stats()[1]
        self.assertEqual(len(done), WINDOW)
        self.assertEqual((stats.duplicates, stats.late, stats.packets_lost), (2, 1, 1))

    def test_earlier_message_arriving_after_the_first_seen(self):
        done, assembler = run(packets(1) + packets(0))
        self.assertEqual([m.seq for m in done], [1, 0])
        self.assertEqual(assembler.stats()[1].messages_missing, 0)

    def test_sequence_wrap_streams_and_restart(self):
        wrap = [p for seq in (0xFFFFFFFE, 0xFFFFFFFF, 0, 1) for p in packets(seq)]
        done, assembler = run(wrap + packets(5000, stream_id=2) + packets(0, stream_id=2))
        stats = assembler.stats()
        self.assertEqual(len(done), 6)
        self.assertEqual((stats[1].messages_missing, stats[1].restarts), (0, 0))
        self.assertEqual((stats[2].messages_missing, stats[2].restarts), (0, 1))


class FrameSenderTests(unittest.TestCase):
    def test_frames_reach_a_receiver_in_order(self):
        assembler, messages = Reassembler(), []
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1", 0))
            sock.settimeout(5)
            sender = frame_sender.FrameSender(sock.getsockname())
            for value in (1, 2):
                sender.submit(bytes([value]) * 3000, 0.01, 1000 + value, 0)
            sender.close()
            while len(messages) < 2:
                message = assembler.add(sock.recv(65536))
                if message is not None:
                    messages.append((message.seq, message.data))
        self.assertEqual(messages, [(0, b"\x01" * 3000), (1, b"\x02" * 3000)])
        self.assertEqual((sender.sent, sender.dropped, sender.failed), (2, 0, 0))

    def test_pacing_leaves_headroom_without_bursting_larger_frames(self):
        period = 1 / 30
        cases = (
            (512 * 512 * 3, 0.5 * period),
            (1920 * 720, 1920 * 720 * 8 / 500_000_000),
            (1280 * 720 * 3, 0.8 * period),
        )
        for frame_bytes, expected_duration in cases:
            with self.subTest(frame_bytes=frame_bytes):
                with patch.object(frame_sender.fe_packet, "send_paced") as send:
                    sender = frame_sender.FrameSender(("127.0.0.1", 9))
                    sender.submit(bytes(frame_bytes), period, 0, 0)
                    sender.close()
                self.assertAlmostEqual(send.call_args.kwargs["duration"], expected_duration)

    def test_full_queue_drops_without_blocking_and_uses_up_the_number(self):
        release = threading.Event()
        seen = []

        def slow_send(*args, seq, **kwargs):
            release.wait(5)
            seen.append(seq)

        with patch.object(frame_sender.fe_packet, "send_paced", slow_send):
            sender = frame_sender.FrameSender(("127.0.0.1", 9))
            submitted = frame_sender.QUEUED_FRAMES + 6
            for _ in range(submitted):
                sender.submit(b"x", 0.01, 0, 0)
            dropped = sender.dropped
            release.set()
            sender.close()
        self.assertGreaterEqual(dropped, 5)
        self.assertEqual(len(seen) + dropped, submitted)
        self.assertEqual(seen, sorted(seen))


class LoopbackTests(unittest.TestCase):
    def test_generator_to_receiver_over_a_socket(self):
        side = 64
        frames = [bytes([value]) * (side * side * 3) for value in (1, 2)]
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "frames.rgb")
            source.write_bytes(b"".join(frames))
            log = Path(folder, "log.csv")
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            bound = threading.Event()
            real_receive = fe_receive.receive

            def receive(*args, **kwargs):
                bound.set()
                return real_receive(*args, **kwargs)

            def sender():
                bound.wait(5)
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    packet_generator.send(sock, ("127.0.0.1", port), frames, 5, 100)

            thread = threading.Thread(target=sender)
            thread.start()
            out = io.StringIO()
            # Signal handlers can only be installed on the main thread, which this is.
            with patch.object(fe_receive, "receive", receive), contextlib.redirect_stdout(out), \
                    patch.object(fe_receive.signal, "signal"):
                code = fe_receive.main([
                    "--port", str(port), "--side", str(side), "--idle-timeout", "1",
                    "--expect", "5", "--compare", str(source), "--log", str(log),
                    "--save", str(Path(folder, "saved"))])
            thread.join(5)
            summary = json.loads(out.getvalue())
            rows = list(csv.DictReader(log.read_text().splitlines()))
            saved = [p.read_bytes() for p in sorted(Path(folder, "saved").iterdir())]
        self.assertEqual((code, summary["messages_complete"], summary["mismatched"]), (0, 5, 0))
        self.assertEqual([row["seq"] for row in rows], ["0", "1", "2", "3", "4"])
        self.assertEqual(saved, [frames[i % 2] for i in range(5)])


if __name__ == "__main__":
    unittest.main()
