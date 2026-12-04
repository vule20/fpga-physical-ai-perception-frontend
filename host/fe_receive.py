#!/usr/bin/env python3
"""Receive frame streams over UDP; check, log, save and display them.

Prints a JSON summary on exit. numpy and OpenCV are needed only for --show.
"""

import argparse
import csv
import json
import signal
import socket
import time
from dataclasses import asdict
from pathlib import Path

import fe_packet
from fe_reassembly import Reassembler


RECEIVE_BUFFER = 32 * 1024 * 1024


def receive(sock, handle, *, expect=None, idle_timeout=None, stop=lambda: False):
    """Reassemble until expect messages, idle_timeout seconds of silence, or stop()."""
    assembler = Reassembler()
    sock.settimeout(0.2)
    buffer = bytearray(65536)
    view = memoryview(buffer)
    complete = 0
    last_packet = None
    while not stop() and (expect is None or complete < expect):
        try:
            size = sock.recv_into(buffer)
        except socket.timeout:
            if (idle_timeout is not None and last_packet is not None
                    and time.monotonic() - last_packet >= idle_timeout):
                break
            continue
        last_packet = time.monotonic()
        message = assembler.add(view[:size])
        if message is not None:
            complete += 1
            handle(message, time.time_ns())
    assembler.flush()
    return assembler


def show(message, side):
    import cv2
    import numpy as np

    image = np.frombuffer(message.data, dtype=np.uint8).reshape(side, side, 3)
    cv2.imshow(f"stream {message.stream_id}", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    cv2.waitKey(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", help="address to listen on")
    parser.add_argument("--port", type=int, default=fe_packet.PORT)
    parser.add_argument("--expect", type=int, help="exit after this many complete messages")
    parser.add_argument("--idle-timeout", type=float,
                        help="exit after this many seconds without a packet, once one arrived")
    parser.add_argument("--log", type=Path, help="CSV with one row per complete message")
    parser.add_argument("--save", type=Path, help="directory for the raw bytes of each message")
    parser.add_argument("--compare", type=Path,
                        help="raw source frames; message seq N must equal frame N modulo count")
    parser.add_argument("--side", type=int, default=512, help="frame width and height, RGB8")
    parser.add_argument("--show", action="store_true", help="display frames (can cause loss)")
    args = parser.parse_args(argv)

    frame_bytes = args.side * args.side * 3
    reference = None
    if args.compare is not None:
        reference = args.compare.read_bytes()
        if not reference or len(reference) % frame_bytes:
            parser.error("--compare must hold whole frames of --side x --side RGB8")
    if args.save is not None:
        args.save.mkdir(parents=True, exist_ok=True)

    stopping = []
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stopping.append(True))

    log_file = args.log.open("w", newline="", encoding="utf-8") if args.log else None
    writer = csv.writer(log_file) if log_file else None
    if writer:
        writer.writerow(["stream_id", "seq", "t_capture", "t_emit", "t_receive", "bytes"])
    mismatched = 0

    def handle(message, t_receive):
        nonlocal mismatched
        if writer:
            writer.writerow([message.stream_id, message.seq, message.t_capture,
                             message.t_emit, t_receive, len(message.data)])
        if reference is not None:
            offset = message.seq % (len(reference) // frame_bytes) * frame_bytes
            mismatched += message.data != reference[offset:offset + frame_bytes]
        if args.save is not None:
            name = f"s{message.stream_id}_{message.seq:010d}.rgb"
            (args.save / name).write_bytes(message.data)
        if args.show and message.msg_type == fe_packet.FRAME and len(message.data) == frame_bytes:
            show(message, args.side)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECEIVE_BUFFER)
            buffer_bytes = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
            sock.bind((args.bind, args.port))
            assembler = receive(sock, handle, expect=args.expect,
                                idle_timeout=args.idle_timeout, stop=lambda: bool(stopping))
    finally:
        if log_file:
            log_file.close()

    streams = {str(key): asdict(value) for key, value in assembler.stats().items()}
    complete = sum(s["messages_complete"] for s in streams.values())
    summary = {"messages_complete": complete, "invalid_datagrams": assembler.invalid,
               "receive_buffer_bytes": buffer_bytes, "streams": streams}
    if reference is not None:
        summary["mismatched"] = mismatched
    print(json.dumps(summary, indent=2))
    bad = ("messages_incomplete", "messages_missing", "inconsistent", "restarts")
    failed = (mismatched or any(s[name] for s in streams.values() for name in bad)
              or (args.expect is not None and complete < args.expect))
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
