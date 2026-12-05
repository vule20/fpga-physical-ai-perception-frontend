#!/usr/bin/env python3
"""UDP control server for the controlled ZCU216 replay overlay.

One thread serves requests and polls ReplayDriver.step(), so the driver is the
only owner of DMA and MMIO. A request waits for any in-flight frame.
"""

import argparse
import json
import logging
import select
import signal
import socket
from collections import OrderedDict
from pathlib import Path

import replay_protocol as protocol
from frame_sender import FrameSender, fe_packet
from replay_driver import (
    ACTIVE, ERRORS, FAULT, FRAME_COUNT, FRAMES_IN, FRAMES_OUT, INPUT_BYTES, MODE,
    MODE_BYPASS, MODE_LOOP, RATE_FPS, RESIZED_BYTES, RUN, STATUS, TIME_HI, TIME_LO, TIME_VERSION,
    VERSION, ReplayDriver,
)


REGISTERS = (VERSION, RUN, MODE, FRAME_COUNT, RATE_FPS, STATUS, FRAMES_IN, FRAMES_OUT, ERRORS)
WRITABLE = (RUN, MODE, FRAME_COUNT, RATE_FPS)
TIME_REGISTERS = (TIME_VERSION, TIME_LO, TIME_HI)
REPLY_CACHE_SIZE = 64
REQUESTS_PER_STEP = 8
POLL_SECONDS = 0.001
IDLE_POLL_SECONDS = 0.05

log = logging.getLogger("replay_server")


class RequestError(Exception):
    def __init__(self, status):
        super().__init__(protocol.STATUS_NAMES[status])
        self.status = status


class ReplayService:
    """Turn request datagrams into driver calls."""

    def __init__(self, driver):
        self.driver = driver
        # Recent replies, so that a retransmitted write is not applied twice.
        self._replies = OrderedDict()

    def handle(self, datagram, peer):
        """Return the reply datagram, or None to ignore a foreign datagram."""
        if len(datagram) < protocol.HEADER.size:
            return None
        magic, version, opcode, request_id, block, status, count = \
            protocol.HEADER.unpack_from(datagram)
        if magic != protocol.MAGIC or opcode & protocol.REPLY:
            return None
        key = (peer, request_id)
        cached = self._replies.get(key)
        if cached is not None and cached[0] == datagram:
            return cached[1]

        records = []
        try:
            if version != protocol.PROTOCOL_VERSION:
                raise RequestError(protocol.UNSUPPORTED_VERSION)
            records = protocol.unpack_records(datagram, count)
            if not records or status != protocol.OK or opcode not in (protocol.READ, protocol.WRITE):
                raise RequestError(protocol.BAD_REQUEST)
            timer = block == protocol.BLOCK_TIME and self.driver.has_timer
            if block != protocol.BLOCK_CAMERA_REPLAY and not timer:
                raise RequestError(protocol.UNKNOWN_BLOCK)
            offsets = [offset for offset, _ in records]
            if len(set(offsets)) != len(offsets):
                raise RequestError(protocol.BAD_REQUEST)
            if any(offset not in (TIME_REGISTERS if timer else REGISTERS) for offset in offsets):
                raise RequestError(protocol.UNKNOWN_REGISTER)
            if opcode == protocol.WRITE:
                if timer:
                    raise RequestError(protocol.READ_ONLY)
                self._write(dict(records))
            values = self.driver.read_time_registers() if timer else self.driver.read_registers()
            records = [(offset, values[offset]) for offset in offsets]
            result = protocol.OK
        except RequestError as error:
            records, result = [], error.status
        except Exception:
            log.exception("request from %s failed", peer)
            records, result = [], protocol.INTERNAL_ERROR

        reply = protocol.pack(opcode | protocol.REPLY, request_id, block, records, status=result)
        self._replies[key] = (datagram, reply)
        while len(self._replies) > REPLY_CACHE_SIZE:
            self._replies.popitem(last=False)
        return reply

    def _write(self, writes):
        """Validate every record before applying any of them."""
        if any(offset not in WRITABLE for offset in writes):
            raise RequestError(protocol.READ_ONLY)
        run = writes.get(RUN)
        if (run not in (None, 0, 1) or writes.get(MODE, 0) & ~(MODE_LOOP | MODE_BYPASS)
                or writes.get(FRAME_COUNT) == 0 or writes.get(RATE_FPS) == 0):
            raise RequestError(protocol.BAD_VALUE)
        if run == 0:
            if len(writes) != 1:
                raise RequestError(protocol.BAD_REQUEST)
            self.driver.stop()
            return

        values = self.driver.read_registers()
        if values[STATUS] == ACTIVE:
            raise RequestError(protocol.BUSY)
        if values[STATUS] == FAULT:
            raise RequestError(protocol.FAULTED)
        values.update(writes)
        if run is None:
            self.driver.configure(values[FRAME_COUNT], values[RATE_FPS], values[MODE])
            return
        if not values[FRAME_COUNT]:
            raise RequestError(protocol.BAD_VALUE)
        self.driver.start(values[FRAME_COUNT], values[RATE_FPS],
                          loop=bool(values[MODE] & MODE_LOOP),
                          bypass=bool(values[MODE] & MODE_BYPASS))


def serve(sock, service, stop_requested, on_frame=None):
    """Serve requests and schedule frames until stop_requested() is true."""
    driver = service.driver
    sock.setblocking(False)
    try:
        while not stop_requested():
            active = driver.snapshot().state == ACTIVE
            select.select([sock], [], [], POLL_SECONDS if active else IDLE_POLL_SECONDS)
            # Bounded, so that a flood of requests cannot starve the replay.
            for _ in range(REQUESTS_PER_STEP):
                try:
                    # One extra byte makes an oversized datagram fail the length check.
                    datagram, peer = sock.recvfrom(protocol.MAX_DATAGRAM + 1)
                except BlockingIOError:
                    break
                reply = service.handle(datagram, peer)
                if reply is not None:
                    try:
                        sock.sendto(reply, peer)
                    except OSError:
                        log.exception("could not reply to %s", peer)
            try:
                frame = driver.step(read_output=on_frame is not None)
                if frame is not None and on_frame is not None:
                    on_frame(*frame)
            except Exception:
                # The driver has recorded the fault; keep serving so the host can read it.
                log.exception("replay step failed")
    finally:
        driver.stop()


def frame_logger(stream, source, reference):
    """Record each completed frame and compare it with what it should contain."""
    import numpy as np

    def record(index, output):
        bypass = len(output) == INPUT_BYTES
        expected = source[index] if bypass else reference[index]
        actual = np.frombuffer(output, dtype=np.uint8)
        error = np.abs(np.subtract(actual, expected, dtype=np.int16)).max()
        print(json.dumps({"index": index, "mode": "bypass" if bypass else "resize",
                          "bytes": len(output), "max_abs_error_lsb": int(error)}),
              file=stream, flush=True)

    return record


def stream_frames(sender, driver, then=None):
    """Return an on_frame hook that sends each frame, after calling then."""

    def hook(index, output):
        if then is not None:
            then(index, output)
        sender.submit(output, 1 / driver.read_registers()[RATE_FPS],
                      driver.capture_ns, driver.pl_minus_monotonic_ns())

    return hook


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path, help="replay_controlled.bit with adjacent .hwh")
    parser.add_argument("frames", type=Path, help="raw 1280x720 RGB8 frames, back to back")
    parser.add_argument("--bind", default="127.0.0.1",
                        help="address to listen on; the protocol has no authentication")
    parser.add_argument("--port", type=int, default=protocol.PORT)
    parser.add_argument("--frame-log", type=Path,
                        help="verification only: write one JSON line per completed frame")
    parser.add_argument("--stream-to", metavar="HOST",
                        help="send each completed frame to this host (data-plane UDP)")
    parser.add_argument("--stream-port", type=int, default=fe_packet.PORT)
    parser.add_argument("--expected", type=Path,
                        help="resized RGB8 reference frames, required with --frame-log")
    args = parser.parse_args()
    if (args.frame_log is None) != (args.expected is None):
        parser.error("--frame-log and --expected go together")
    size = args.frames.stat().st_size
    if not size or size % INPUT_BYTES:
        parser.error("the frame file must hold whole 1280x720 RGB8 frames")
    count = size // INPUT_BYTES
    if args.expected is not None and args.expected.stat().st_size != count * RESIZED_BYTES:
        parser.error("the reference must hold one resized frame per source frame")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    import numpy as np
    from pynq import MMIO, Overlay, allocate

    stop = []
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda *_: stop.append(True))

    # Bind first: a second server must fail before it reprograms the PL.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((args.bind, args.port))
        source = np.memmap(args.frames, dtype=np.uint8, mode="r", shape=(count, INPUT_BYTES))
        overlay = Overlay(str(args.overlay.resolve()))
        # PYNQ lists a module-reference block as a hierarchy, so map its page directly.
        block = overlay.ip_dict["frame_time"]
        timer = MMIO(block["phys_addr"], block["addr_range"])
        with allocate(shape=(INPUT_BYTES,), dtype=np.uint8) as send, \
                allocate(shape=(INPUT_BYTES,), dtype=np.uint8) as receive:
            service = ReplayService(ReplayDriver(overlay, source, send, receive, timer))
            stream = on_frame = None
            if args.frame_log is not None:
                reference = np.memmap(args.expected, dtype=np.uint8, mode="r",
                                      shape=(count, RESIZED_BYTES))
                stream = args.frame_log.open("w", encoding="utf-8")
                on_frame = frame_logger(stream, source, reference)
            sender = None
            if args.stream_to is not None:
                sender = FrameSender((args.stream_to, args.stream_port))
                on_frame = stream_frames(sender, service.driver, on_frame)
            try:
                log.info("serving %d source frames on %s:%d", count, args.bind, args.port)
                serve(sock, service, lambda: bool(stop), on_frame)
            finally:
                if sender is not None:
                    sender.close()
                    log.info("stream: %d frames sent, %d dropped, %d failed",
                             sender.sent, sender.dropped, sender.failed)
                if stream is not None:
                    stream.close()
    log.info("stopped")


if __name__ == "__main__":
    main()
