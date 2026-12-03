#!/usr/bin/env python3
"""Prepare contiguous input frames and OpenCV references for the HLS testbench."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="directory produced by prepare_droid_replay.py")
    parser.add_argument("output", type=Path, help="new directory for C simulation inputs and outputs")
    parser.add_argument("--frames", type=int, default=20)
    args = parser.parse_args()
    manifest = json.loads((args.fixture / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["width"], manifest["height"], manifest["pixel_format"]) != (1280, 720, "RGB8"):
        parser.error("expected a 1280x720 RGB8 fixture")
    if not 1 <= args.frames <= manifest["frame_count"]:
        parser.error("frame count must be between 1 and the fixture frame count")

    if args.output.exists():
        parser.error("output directory already exists")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temporary:
        staging = Path(temporary) / "reference"
        staging.mkdir()
        with (args.fixture / manifest["frames_file"]).open("rb") as source, \
                (staging / "input.rgb").open("wb") as inputs, \
                (staging / "expected.rgb").open("wb") as expected:
            for index in range(args.frames):
                frame = source.read(1280 * 720 * 3)
                if hashlib.sha256(frame).hexdigest() != manifest["frame_sha256"][index]:
                    raise ValueError(f"frame {index} checksum does not match the fixture")
                image = np.frombuffer(frame, dtype=np.uint8).reshape((720, 1280, 3))
                inputs.write(frame)
                expected.write(cv2.resize(image, (512, 512), interpolation=cv2.INTER_LINEAR).tobytes())
        staging.rename(args.output)
    print(f"Wrote {args.frames} reference frames using OpenCV {cv2.__version__}")


if __name__ == "__main__":
    main()
