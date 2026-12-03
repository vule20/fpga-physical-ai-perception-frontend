#!/usr/bin/env python3
"""Verify UDP replay control from the desktop against a running board server.

Counters read over UDP are compared with the server's --frame-log, which this
script reads over SSH.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


CTL = Path(__file__).resolve().with_name("replay_ctl.py")


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="board address for UDP")
    parser.add_argument("--ssh", required=True, help="SSH destination of the board")
    parser.add_argument("--frame-log", required=True, help="the server's --frame-log path")
    parser.add_argument("--source-frames", type=int, required=True)
    args = parser.parse_args()

    def ctl(*command, expect=0):
        argv = [sys.executable, str(CTL), "--host", args.host, *command]
        print("$ replay_ctl.py", "--host <board>", *command)
        done = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        print((done.stdout or done.stderr).strip())
        check(done.returncode == expect, f"unexpected exit status {done.returncode}")
        return json.loads(done.stdout) if expect == 0 else done.stderr

    def frame_log():
        done = subprocess.run(["ssh", args.ssh, "cat", args.frame_log],
                              capture_output=True, text=True, check=True, timeout=30)
        return [json.loads(line) for line in done.stdout.splitlines()]

    def wait_idle():
        deadline = time.monotonic() + 60
        while (status := ctl("status"))["state"] == "active":
            check(time.monotonic() < deadline, "run did not finish")
            time.sleep(1)
        return status

    def verify(name, status, before, mode, expected_count=None):
        frames = frame_log()[before:]
        count = len(frames)
        check(status["state"] == "idle" and status["errors"] == 0, f"{name}: bad state")
        check(status["frames_in"] == status["frames_out"] == count,
              f"{name}: counters differ from {count} logged frames")
        check(expected_count in (None, count), f"{name}: expected {expected_count} frames")
        check([f["index"] for f in frames] == [i % args.source_frames for i in range(count)],
              f"{name}: wrong source order")
        size, tolerance = (2764800, 0) if mode == "bypass" else (786432, 1)
        check(all(f["mode"] == mode and f["bytes"] == size for f in frames), f"{name}: wrong route")
        error = max(f["max_abs_error_lsb"] for f in frames)
        check(error <= tolerance, f"{name}: error {error} LSB")
        return {"run": name, "frames_in": status["frames_in"], "frames_out": status["frames_out"],
                "frames_logged": count, "errors": status["errors"], "max_abs_error_lsb": error}

    results = []
    ctl("version")

    def finite(name, mode, count, *options):
        before = len(frame_log())
        ctl("start", *options, *(["--bypass"] if mode == "bypass" else []))
        results.append(verify(name, wait_idle(), before, mode, count))

    source = args.source_frames
    finite("resize, frame limit", "resize", 5, "--frames", "5", "--rate", "5")
    finite("resize, source exhaustion", "resize", source, "--frames", str(source + 10))
    finite("bypass, loop", "bypass", source + 5,
           "--frames", str(source + 5), "--rate", "5", "--loop")

    for mode in ("bypass", "resize"):
        before = len(frame_log())
        run = ["start", "--frames", "100000", "--rate", "5", "--loop"]
        run += ["--bypass"] if mode == "bypass" else []
        check(ctl(*run)["state"] == "active", "start did not become active")
        ctl(*run, expect=1)
        time.sleep(3)
        stopped = ctl("stop")
        time.sleep(2)
        check(ctl("status") == stopped, "counters moved after stop")
        check(stopped["frames_out"] > 0, "stopped before any frame")
        results.append(verify(f"{mode}, stop", stopped, before, mode))

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
