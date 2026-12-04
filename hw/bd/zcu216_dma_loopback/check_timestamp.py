#!/usr/bin/env python3
"""Verify PL frame capture times on the controlled ZCU216 overlay."""

import argparse
import json
import statistics
import time
from pathlib import Path

from replay_driver import ACTIVE, INPUT_BYTES, ReplayDriver


VERSION = 0x00
TIME_LO = 0x08
TIME_HI = 0x0C
CAPTURE_LO = 0x10
CAPTURE_HI = 0x14
FRAME_COUNT = 0x18


def read64(page, low):
    # Reading the low word stores the high word, so keep this order.
    value = page.read(low)
    return value | page.read(low + 4) << 32


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(driver, page, frames, rate, bypass):
    first_count = page.read(FRAME_COUNT)
    captures = []
    before_pl, before_arm = read64(page, TIME_LO), time.monotonic()
    driver.start(frames, rate, loop=True, bypass=bypass)
    deadline = time.monotonic() + frames / rate + 10
    while driver.snapshot().state == ACTIVE:
        check(time.monotonic() < deadline, "replay did not finish")
        if driver.step(read_output=False) is None:
            time.sleep(0.001)
            continue
        captures.append(read64(page, CAPTURE_LO))
        now = read64(page, TIME_LO)
        check(captures[-1] < now, "capture time is not in the past")
        check(page.read(FRAME_COUNT) == (first_count + len(captures)) & 0xFFFFFFFF,
              "the PL counted a different number of frames")
    after_pl, after_arm = read64(page, TIME_LO), time.monotonic()

    check(len(captures) == frames, "not every frame completed")
    intervals = [(b - a) / 1e6 for a, b in zip(captures, captures[1:])]
    check(min(intervals) > 0, "capture times did not increase")
    median = statistics.median(intervals)
    check(abs(median - 1000 / rate) < 0.02 * 1000 / rate, "interval disagrees with the rate")
    return {
        "mode": "bypass" if bypass else "resize", "frames": frames, "requested_fps": rate,
        "interval_mean_ms": statistics.mean(intervals),
        "interval_median_ms": median,
        "interval_p99_ms": statistics.quantiles(intervals, n=100, method="inclusive")[-1],
        "interval_min_ms": min(intervals), "interval_max_ms": max(intervals),
        "pl_against_arm_clock_ppm":
            ((after_pl - before_pl) / 1e9 / (after_arm - before_arm) - 1) * 1e6,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path)
    parser.add_argument("frames", type=Path, help="raw 1280x720 RGB8 frames")
    parser.add_argument("--count", type=int, default=900, help="frames per run")
    parser.add_argument("--rate", type=int, default=30)
    args = parser.parse_args()

    import numpy as np
    from pynq import MMIO, Overlay, allocate

    size = args.frames.stat().st_size
    if args.count < 3 or args.rate < 1 or not size or size % INPUT_BYTES:
        parser.error("need at least 3 frames, a positive rate and whole source frames")
    source = np.memmap(args.frames, dtype=np.uint8, mode="r",
                       shape=(size // INPUT_BYTES, INPUT_BYTES))
    overlay = Overlay(str(args.overlay.resolve()))
    # PYNQ lists a module-reference block as a hierarchy, so map its page directly.
    block = overlay.ip_dict["frame_time"]
    page = MMIO(block["phys_addr"], block["addr_range"])
    with allocate(shape=(INPUT_BYTES,), dtype=np.uint8) as send, \
            allocate(shape=(INPUT_BYTES,), dtype=np.uint8) as receive:
        driver = ReplayDriver(overlay, source, send, receive)
        check(page.read(VERSION) == 1, "unexpected timestamp block version")
        results = [run(driver, page, args.count, args.rate, bypass)
                   for bypass in (False, True)]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
