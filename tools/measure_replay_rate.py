#!/usr/bin/env python3
"""Measure the replay rate of a running board server from the desktop.

The rate is the frames_out difference between the first and last status reads of
an active run, divided by the desktop time between them.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


CTL = Path(__file__).resolve().with_name("replay_ctl.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="board address")
    parser.add_argument("--rate", type=int, default=30)
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--bypass", action="store_true")
    args = parser.parse_args()
    if args.rate < 1 or args.seconds < 10:
        parser.error("--rate must be positive and --seconds at least 10")

    def ctl(*command):
        argv = [sys.executable, str(CTL), "--host", args.host, *command]
        return json.loads(subprocess.check_output(argv, timeout=30))

    frames = args.rate * args.seconds
    ctl("start", "--frames", str(frames), "--rate", str(args.rate), "--loop",
        *(["--bypass"] if args.bypass else []))
    first = last = None
    try:
        while (status := ctl("status"))["state"] == "active":
            last = (time.monotonic(), status["frames_out"])
            first = first or last
            time.sleep(1)
    except BaseException:
        ctl("stop")
        raise
    result = {
        "mode": status["mode"], "requested_fps": args.rate,
        "measured_fps": (last[1] - first[1]) / (last[0] - first[0]),
        "window_seconds": last[0] - first[0], "state": status["state"],
        "frames_in": status["frames_in"], "frames_out": status["frames_out"],
        "errors": status["errors"],
    }
    print(json.dumps(result, indent=2))
    return int(not (status["state"] == "idle" and status["errors"] == 0
                    and status["frames_in"] == status["frames_out"] == frames))


if __name__ == "__main__":
    raise SystemExit(main())
