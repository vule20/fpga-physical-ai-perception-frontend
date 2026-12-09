#!/usr/bin/env python3
"""Write packed raster RGB8 and NumPy patch-order reference files."""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from models.patch_filter import PatchFilter


def read_clip(path, count):
    cap = cv2.VideoCapture(str(path))
    try:
        for index in range(count):
            ok, bgr = cap.read()
            if not ok:
                raise ValueError(f"{path}: could not read frame {index + 1} of {count}")
            resized = cv2.resize(bgr, (512, 512), interpolation=cv2.INTER_LINEAR)
            yield cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the reference")
    parser.add_argument("--clip", type=Path, action="append", default=[])
    parser.add_argument("--frames-per-clip", type=int, default=10)
    args = parser.parse_args()
    if args.frames_per_clip < 1:
        parser.error("--frames-per-clip must be positive")

    split = PatchFilter(patch=16).split
    rng = np.random.default_rng(42)
    synthetic = rng.integers(0, 256, size=(512, 512, 3), dtype=np.uint8)
    args.output.mkdir(parents=True)
    with (args.output / "input.rgb").open("wb") as raster, (
        args.output / "expected.rgb"
    ).open("wb") as expected:
        raster.write(synthetic.tobytes())
        expected.write(split(synthetic).tobytes())
        for clip in args.clip:
            for frame in read_clip(clip, args.frames_per_clip):
                raster.write(frame.tobytes())
                expected.write(split(frame).tobytes())

    print(f"Wrote 1 synthetic frame and {len(args.clip) * args.frames_per_clip} clip frames")


if __name__ == "__main__":
    main()
