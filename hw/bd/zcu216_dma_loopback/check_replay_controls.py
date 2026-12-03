#!/usr/bin/env python3
"""Verify replay controls and frame integrity on the ZCU216."""

import argparse
import json
import statistics
import time
from pathlib import Path

from replay_driver import (
    ACTIVE, FRAME_COUNT, IDLE, INPUT_BYTES, MODE, MODE_BYPASS, MODE_LOOP, RATE_FPS,
    REGISTER_VERSION, RESIZED_BYTES, RUN, VERSION, ReplayDriver, ReplayStatus,
)


def next_frame(driver):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        frame = driver.step()
        if frame is not None:
            return frame
        time.sleep(0.001)
    raise TimeoutError("expected a replay frame")


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()

    import numpy as np
    from pynq import Clocks, Overlay, allocate

    # Two distinct frames make both wrapping and non-looping exhaustion observable.
    source = np.memmap(args.reference / "input.rgb", dtype=np.uint8, mode="r", shape=(2, INPUT_BYTES))
    reference = np.memmap(args.reference / "expected.rgb", dtype=np.uint8, mode="r", shape=(2, RESIZED_BYTES))
    check(not np.array_equal(source[0], source[1]), "the first two source frames must differ")
    overlay = Overlay(str(args.overlay.resolve()))
    with allocate(shape=(INPUT_BYTES,), dtype=np.uint8) as send, \
            allocate(shape=(INPUT_BYTES,), dtype=np.uint8) as receive:
        driver = ReplayDriver(overlay, source, send, receive)
        check(driver.regs.read(VERSION) == REGISTER_VERSION, "unexpected register version")
        check(driver.snapshot() == ReplayStatus(IDLE, 0, 0, 0), "incorrect initial counters")

        driver.start(5)
        check(driver.regs.read(RUN) == 1 and driver.snapshot().state == ACTIVE, "start not reflected in MMIO")
        errors = []
        for expected_index in (0, 1):
            index, output = next_frame(driver)
            check(index == expected_index, "non-looping frame out of order")
            diff = np.abs(np.subtract(np.frombuffer(output, dtype=np.uint8), reference[index], dtype=np.int16))
            errors.append(int(diff.max()))
        check(max(errors) <= 1, "resized readback exceeds 1 LSB")
        check(driver.snapshot() == ReplayStatus(IDLE, 2, 2, 0), "incorrect counters at source exhaustion")

        driver.start(3, rate_fps=5, loop=True, bypass=True)
        check(driver.regs.read(MODE) == MODE_LOOP | MODE_BYPASS, "incorrect loop or bypass bits")
        check(driver.regs.read(FRAME_COUNT) == 3 and driver.regs.read(RATE_FPS) == 5, "incorrect settings")
        completion = []
        for expected_index in (0, 1, 0):
            index, output = next_frame(driver)
            completion.append(time.monotonic())
            check(index == expected_index and output == source[index].tobytes(), "incorrect bypass readback")
        check(driver.snapshot() == ReplayStatus(IDLE, 3, 3, 0), "incorrect counters at frame limit")
        intervals_ms = [(b - a) * 1000 for a, b in zip(completion, completion[1:])]
        check(min(intervals_ms) >= 190, "replay rate did not honor 5 fps pacing")

        driver.start(4, loop=True)
        index, output = next_frame(driver)
        diff = np.abs(np.subtract(np.frombuffer(output, dtype=np.uint8), reference[0], dtype=np.int16))
        check(index == 0 and diff.max() <= 1, "resize failed after leaving bypass")
        driver.stop()
        check(driver.regs.read(RUN) == 0 and driver.step() is None, "stop allowed another frame")
        check(driver.snapshot() == ReplayStatus(IDLE, 1, 1, 0), "incorrect counters after stop")

    print(json.dumps({
        "dma_clock_mhz": Clocks.fclk0_mhz,
        "resize_clock_mhz": Clocks.fclk1_mhz,
        "register_version": REGISTER_VERSION,
        "resize_frames_verified": 3,
        "resize_max_error_lsb": max(errors + [int(diff.max())]),
        "bypass_frames_verified": 3,
        "bypass_median_frame_interval_ms": statistics.median(intervals_ms),
        "frames_in_out_after_stop": [1, 1],
        "dma_errors": 0,
    }, indent=2))


if __name__ == "__main__":
    main()
