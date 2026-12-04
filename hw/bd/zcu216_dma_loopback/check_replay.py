#!/usr/bin/env python3
"""Verify DROID frame readback through the ZCU216 AXI DMA loopback."""

import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path


DMA_SEND_CONTROL = 0x00
DMA_RESET = 1 << 2
DMA_TIMEOUT_SECONDS = 1
DMA_POLL_SECONDS = 0.00005


def wait_for_transfer(dma):
    deadline = time.monotonic() + DMA_TIMEOUT_SECONDS
    while not (dma.sendchannel.idle and dma.recvchannel.idle):
        if dma.sendchannel.error or dma.recvchannel.error:
            raise RuntimeError(f"AXI DMA error: {dma.register_map}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"AXI DMA timed out: {dma.register_map}")
        # Let the packet sender thread run while the DMA is in flight.
        time.sleep(DMA_POLL_SECONDS)
    dma.sendchannel.wait()
    dma.recvchannel.wait()


def reset_dma(dma):
    dma.mmio.write(DMA_SEND_CONTROL, DMA_RESET)
    deadline = time.monotonic() + DMA_TIMEOUT_SECONDS
    while dma.mmio.read(DMA_SEND_CONTROL) & DMA_RESET:
        if time.monotonic() >= deadline:
            raise TimeoutError("AXI DMA did not acknowledge reset")


def replay(dma, source, send, receive, manifest, count):
    starts = []
    fps = manifest["fps"]
    checksums = manifest["frame_sha256"]
    for index in range(count):
        frame_index = index % len(checksums)
        send[:] = source[frame_index]
        if starts:
            delay = starts[0] + index / fps - time.monotonic()
            if delay > 0:
                time.sleep(delay)

        dma.recvchannel.transfer(receive)
        starts.append(time.monotonic())
        dma.sendchannel.transfer(send)
        wait_for_transfer(dma)
        if dma.recvchannel.transferred != receive.nbytes:
            raise RuntimeError(f"Frame {index}: short DMA write ({dma.recvchannel.transferred} bytes)")
        # Hash a CPU-cached copy rather than reading the DMA mapping in OpenSSL.
        if hashlib.sha256(receive.tobytes()).hexdigest() != checksums[frame_index]:
            raise RuntimeError(f"Frame {index}: SHA-256 differs from manifest entry {frame_index}")

    elapsed = time.monotonic() - starts[0]
    target_ms = 1000 / fps
    intervals = [(b - a) * 1000 for a, b in zip(starts, starts[1:])]
    result = {
        "frames_verified": count,
        "frame_bytes": send.nbytes,
        "target_fps": fps,
        "elapsed_seconds": elapsed,
        "dma_read_plus_write_MBps": 2 * count * send.nbytes / elapsed / 1e6,
        "timing_source": "Arm software clock at DMA submission",
    }
    if len(intervals) >= 2:
        jitter = [abs(interval - target_ms) for interval in intervals]
        result.update(
            measured_fps=len(intervals) / (starts[-1] - starts[0]),
            median_interval_ms=statistics.median(intervals),
            p99_interval_ms=statistics.quantiles(intervals, n=100, method="inclusive")[-1],
            median_abs_jitter_ms=statistics.median(jitter),
            p99_abs_jitter_ms=statistics.quantiles(jitter, n=100, method="inclusive")[-1],
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path, help="loopback .bit with adjacent .hwh")
    parser.add_argument("fixture", type=Path, help="directory containing manifest.json and frames.rgb")
    parser.add_argument("--frames", type=int, default=1,
                        help="number of frames to verify, cycling through the fixture as needed")
    args = parser.parse_args()
    if args.frames < 1:
        parser.error("--frames must be positive")

    import numpy as np
    from pynq import Overlay, allocate

    manifest = json.loads((args.fixture / "manifest.json").read_text(encoding="utf-8"))
    width, height = manifest["width"], manifest["height"]
    frame_bytes = manifest["frame_bytes"]
    frame_count = manifest["frame_count"]
    frames = args.fixture / manifest["frames_file"]
    if (manifest["pixel_format"] != "RGB8" or frame_bytes != width * height * 3
            or not 0 < frame_count == len(manifest["frame_sha256"])
            or frames.stat().st_size != frame_count * frame_bytes or manifest["fps"] <= 0):
        raise ValueError("Fixture layout or size does not match the manifest")
    source = np.memmap(frames, dtype=np.uint8, mode="r", shape=(frame_count, frame_bytes))
    overlay = Overlay(str(args.overlay.resolve()))
    with allocate(shape=(frame_bytes,), dtype=np.uint8) as send, \
            allocate(shape=(frame_bytes,), dtype=np.uint8) as receive:
        dma = overlay.dma
        try:
            result = replay(dma, source, send, receive, manifest, args.frames)
        except (Exception, KeyboardInterrupt):
            reset_dma(dma)
            raise
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
