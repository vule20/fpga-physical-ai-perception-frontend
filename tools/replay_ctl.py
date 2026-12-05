#!/usr/bin/env python3
"""Control ZCU216 camera replay from the desktop over UDP."""

import argparse
import json
import secrets
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hw" / "bd" / "zcu216_dma_loopback"))
import replay_protocol as protocol  # noqa: E402
from replay_driver import (  # noqa: E402
    ERRORS, FRAME_COUNT, FRAMES_IN, FRAMES_OUT, MODE, MODE_BYPASS, MODE_LOOP, RATE_FPS,
    RUN, STATUS, VERSION,
)


STATUS_REGISTERS = (RUN, MODE, FRAME_COUNT, RATE_FPS, STATUS, FRAMES_IN, FRAMES_OUT, ERRORS)
STATE_NAMES = {0: "idle", 1: "active", 2: "fault"}


class ControlError(RuntimeError):
    pass


def transact(sock, opcode, records, timeout=1.0, attempts=3,
             block_id=protocol.BLOCK_CAMERA_REPLAY):
    """Send one request, resending the same datagram until its reply arrives."""
    request_id = secrets.randbits(32)
    request = protocol.pack(opcode, request_id, block_id, records)
    for _ in range(attempts):
        deadline = time.monotonic() + timeout
        try:
            sock.send(request)
            while (remaining := deadline - time.monotonic()) > 0:
                sock.settimeout(remaining)
                reply = sock.recv(protocol.MAX_DATAGRAM + 1)
                if len(reply) < protocol.HEADER.size:
                    continue
                magic, version, reply_op, reply_id, block, status, count = \
                    protocol.HEADER.unpack_from(reply)
                if (magic != protocol.MAGIC or reply_id != request_id
                        or reply_op != opcode | protocol.REPLY):
                    continue
                if status != protocol.OK:
                    raise ControlError(protocol.STATUS_NAMES.get(status, f"error {status}"))
                values = protocol.unpack_records(reply, count)
                if (version != protocol.PROTOCOL_VERSION or block != block_id
                        or values is None
                        or [offset for offset, _ in values] != [offset for offset, _ in records]):
                    raise ControlError("malformed reply")
                return dict(values)
        except socket.timeout:
            pass
        except ConnectionRefusedError:
            raise ControlError("nothing is listening on that address and port") from None
    raise ControlError("no reply; the request may or may not have been applied")


def positive(text):
    value = int(text)
    if not 1 <= value <= 0xFFFFFFFF:
        raise argparse.ArgumentTypeError("must be a positive 32-bit integer")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="board address")
    parser.add_argument("--port", type=int, default=protocol.PORT)
    parser.add_argument("--timeout", type=float, default=1.0, help="seconds per attempt")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", help="configure and start a run")
    start.add_argument("--frames", type=positive, required=True, help="frame count")
    start.add_argument("--rate", type=positive, default=30, help="frames per second")
    start.add_argument("--loop", action="store_true", help="wrap the source")
    start.add_argument("--bypass", action="store_true", help="skip resize")
    commands.add_parser("stop", help="stop after any in-flight frame")
    commands.add_parser("status", help="read settings, state and counters")
    commands.add_parser("version", help="read the protocol and register versions")
    args = parser.parse_args(argv)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((args.host, args.port))

            def request(opcode, records):
                return transact(sock, opcode, records, timeout=args.timeout)

            version = request(protocol.READ, [(VERSION, 0)])[VERSION]
            if args.command == "version":
                print(json.dumps({"protocol_version": protocol.PROTOCOL_VERSION,
                                  "register_version": version}))
                return 0
            if version != 1:
                raise ControlError(f"unsupported register version {version}")
            if args.command == "start":
                mode = (MODE_LOOP if args.loop else 0) | (MODE_BYPASS if args.bypass else 0)
                request(protocol.WRITE, [(MODE, mode), (FRAME_COUNT, args.frames),
                                         (RATE_FPS, args.rate), (RUN, 1)])
            elif args.command == "stop":
                request(protocol.WRITE, [(RUN, 0)])
            values = request(protocol.READ, [(offset, 0) for offset in STATUS_REGISTERS])
    except (ControlError, OSError) as error:
        print(f"replay_ctl: {error}", file=sys.stderr)
        return 1

    print(json.dumps({
        "state": STATE_NAMES.get(values[STATUS], values[STATUS]),
        "run": values[RUN],
        "mode": "bypass" if values[MODE] & MODE_BYPASS else "resize",
        "loop": bool(values[MODE] & MODE_LOOP),
        "frame_count": values[FRAME_COUNT],
        "rate_fps": values[RATE_FPS],
        "frames_in": values[FRAMES_IN],
        "frames_out": values[FRAMES_OUT],
        "errors": values[ERRORS],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
