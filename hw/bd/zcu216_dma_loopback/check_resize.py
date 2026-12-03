#!/usr/bin/env python3
"""Compare ZCU216 DMA resize readback with the HLS OpenCV reference."""

import argparse
import json
import statistics
import time
from pathlib import Path

from check_replay import reset_dma, wait_for_transfer


INPUT_BYTES = 1280 * 720 * 3
OUTPUT_BYTES = 512 * 512 * 3
AP_CONTROL = 0x00
AP_START = 1
TOLERANCE_LSB = 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path, help="resize overlay .bit with adjacent .hwh")
    parser.add_argument("reference", type=Path, help="directory from prepare_reference.py")
    parser.add_argument("--frames", type=int, default=20)
    args = parser.parse_args()
    if args.frames < 1:
        parser.error("--frames must be positive")

    input_path = args.reference / "input.rgb"
    expected_path = args.reference / "expected.rgb"
    for path, frame_bytes in ((input_path, INPUT_BYTES), (expected_path, OUTPUT_BYTES)):
        size = path.stat().st_size
        if size < args.frames * frame_bytes or size % frame_bytes:
            parser.error(f"{path.name} does not contain the requested number of complete frames")

    import numpy as np
    from pynq import Clocks, Overlay, allocate

    inputs = np.memmap(input_path, dtype=np.uint8, mode="r", shape=(args.frames, INPUT_BYTES))
    expected = np.memmap(expected_path, dtype=np.uint8, mode="r", shape=(args.frames, OUTPUT_BYTES))
    overlay = Overlay(str(args.overlay.resolve()))
    dma = overlay.dma
    resize = overlay.resize

    transfer_ms = []
    max_error = total_error = above_tolerance = 0
    with allocate(shape=(INPUT_BYTES,), dtype=np.uint8) as send, \
            allocate(shape=(OUTPUT_BYTES,), dtype=np.uint8) as receive:
        try:
            for index in range(args.frames):
                send[:] = inputs[index]
                dma.recvchannel.transfer(receive)
                start = time.perf_counter()
                resize.write(AP_CONTROL, AP_START)
                dma.sendchannel.transfer(send)
                wait_for_transfer(dma)
                transfer_ms.append((time.perf_counter() - start) * 1000)
                if dma.recvchannel.transferred != OUTPUT_BYTES:
                    raise RuntimeError(f"Frame {index}: short DMA write ({dma.recvchannel.transferred} bytes)")

                actual = np.frombuffer(receive.tobytes(), dtype=np.uint8)
                diff = np.abs(np.subtract(actual, expected[index], dtype=np.int16))
                max_error = max(max_error, int(diff.max()))
                total_error += int(diff.sum())
                above_tolerance += int(np.count_nonzero(diff > TOLERANCE_LSB))
        except (Exception, KeyboardInterrupt):
            reset_dma(dma)
            raise

    print(json.dumps({
        "frames_compared": args.frames,
        "dma_clock_mhz": Clocks.fclk0_mhz,
        "resize_clock_mhz": Clocks.fclk1_mhz,
        "max_abs_error_lsb": max_error,
        "mean_abs_error_lsb": total_error / (args.frames * OUTPUT_BYTES),
        "channel_samples_above_1_lsb": above_tolerance,
        "median_transfer_ms": statistics.median(transfer_ms),
        "timing_source": "Arm software clock, resize start through DMA completion",
    }, indent=2))
    return int(above_tolerance > 0)


if __name__ == "__main__":
    raise SystemExit(main())
