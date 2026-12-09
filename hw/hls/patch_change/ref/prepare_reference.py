#!/usr/bin/env python3
"""Write patch-order input plus Python filter decisions and selected RGB8 bytes."""

import argparse
import itertools
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from hw.hls.patchify.ref.prepare_reference import read_clip
from models.patch_filter import PatchFilter


def fixtures(clips, frames_per_clip):
    base = np.full((512, 512, 3), 64, dtype=np.uint8)
    base[16:32, :16] = 0
    first_change = base.copy()
    first_change[:16, :16] = 68
    first_change[:16, 16:32] = 69
    first_change[:16, 32:48] = 59
    first_change[16:32, :16] = 255
    drift = base.copy()
    drift[:16, :16] = 69
    drift[:16, 16:32] = 65
    drift[:16, 32:48] = 63

    frames = itertools.chain(
        (base, first_change, drift, drift),
        *(read_clip(clip, frames_per_clip) for clip in clips),
    )
    for frame in frames:
        yield frame
    # With 26 recorded inputs, the repeats land on and after the 30-frame refresh.
    yield frame
    yield frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the fixture")
    parser.add_argument("--clip", type=Path, action="append", default=[])
    parser.add_argument("--frames-per-clip", type=int, default=13)
    parser.add_argument("--threshold", type=int, default=4)
    parser.add_argument("--refresh-period", type=int, default=30)
    args = parser.parse_args()
    if (args.frames_per_clip < 1 or not 0 <= args.threshold <= 255 or
            not 0 <= args.refresh_period < 2**32):
        parser.error("invalid frame count, uint8 threshold or uint32 refresh period")

    patch_filter = PatchFilter(threshold=args.threshold, refresh_period=args.refresh_period)
    args.output.mkdir(parents=True)
    with (
        (args.output / "input.rgb").open("wb") as source,
        (args.output / "decisions.bin").open("wb") as decisions,
        (args.output / "selected.rgb").open("wb") as selected,
    ):
        for frame in fixtures(args.clip, args.frames_per_clip):
            source.write(patch_filter.split(frame).tobytes())
            filtered = patch_filter.step(frame)
            mask = np.zeros(1024, dtype=np.uint8)
            mask[filtered.indices] = 1
            decisions.write(mask.tobytes())
            selected.write(filtered.patches.tobytes())

    count = 6 + len(args.clip) * args.frames_per_clip
    print(f"Wrote {count} frames with threshold {args.threshold} and period {args.refresh_period}")


if __name__ == "__main__":
    main()
