#!/usr/bin/env python3
"""Send raw frames as UDP packets in the project's format, to test the receiver."""

import argparse
import json
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
import fe_packet  # noqa: E402


# Packets sent back to back between pacing sleeps.
BATCH = 8


def send(sock, address, frames, count, fps, *, stream_id=1,
         payload_size=fe_packet.DEFAULT_PAYLOAD, spread=0.8):
    """Send count frames on an absolute schedule, cycling through frames.

    spread is the fraction of each frame period over which its packets are
    paced; 0 sends every frame as one burst.
    """
    start = time.monotonic()
    packets = 0
    for seq in range(count):
        frame_start = start + seq / fps
        _sleep_until(frame_start)
        frame = frames[seq % len(frames)]
        fragments = (len(frame) + payload_size - 1) // payload_size
        for index, datagram in enumerate(fe_packet.fragment(
                frame, msg_type=fe_packet.FRAME, stream_id=stream_id, seq=seq,
                t_capture=time.time_ns(), clock=time.time_ns, payload_size=payload_size)):
            if spread and index and not index % BATCH:
                _sleep_until(frame_start + spread * index / fragments / fps)
            sock.sendto(datagram, address)
            packets += 1
    return packets, time.monotonic() - start


def _sleep_until(deadline):
    delay = deadline - time.monotonic()
    if delay > 0:
        time.sleep(delay)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path, help="raw RGB8 frames, back to back")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=fe_packet.PORT)
    parser.add_argument("--count", type=int, default=30, help="frames to send")
    parser.add_argument("--fps", type=float, default=30)
    parser.add_argument("--side", type=int, default=512, help="frame width and height")
    parser.add_argument("--payload", type=int, default=fe_packet.DEFAULT_PAYLOAD)
    parser.add_argument("--spread", type=float, default=0.8,
                        help="fraction of the frame period to pace packets over; 0 is a burst")
    args = parser.parse_args(argv)
    if not 0 <= args.spread <= 1:
        parser.error("--spread must be 0 to 1")
    if args.count < 1 or args.fps <= 0 or args.side < 1:
        parser.error("--count, --fps and --side must be positive")

    frame_bytes = args.side * args.side * 3
    data = args.frames.read_bytes()
    if not data or len(data) % frame_bytes:
        parser.error("the file must hold whole frames of --side x --side RGB8")
    view = memoryview(data)
    frames = [view[i:i + frame_bytes] for i in range(0, len(data), frame_bytes)]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        packets, elapsed = send(sock, (args.host, args.port), frames, args.count, args.fps,
                                payload_size=args.payload, spread=args.spread)
    print(json.dumps({"frames_sent": args.count, "packets_sent": packets,
                      "elapsed_seconds": elapsed,
                      "payload_Mbps": args.count * frame_bytes * 8 / elapsed / 1e6}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
