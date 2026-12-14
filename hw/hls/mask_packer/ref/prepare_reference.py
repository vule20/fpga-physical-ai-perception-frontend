#!/usr/bin/env python3
"""Generate patch-change stream inputs and exact patch_set reference bytes."""

import argparse
import itertools
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from hw.hls.patchify.ref.prepare_reference import read_clip
from models.patch_filter import PatchFilter


PATCH_COUNT = 1024


def cases(clips, frames_per_clip):
    rng = np.random.default_rng(42)
    synthetic = rng.integers(0, 256, size=(PATCH_COUNT, 16, 16, 3), dtype=np.uint8)
    for indices in (tuple(range(PATCH_COUNT)), (), (1023,), (7, 8),
                    (63, 64, 1023), (0, 511, 512, 1023)):
        yield indices, synthetic[list(indices)]

    patch_filter = PatchFilter(threshold=4, refresh_period=30)
    for frame in itertools.chain.from_iterable(read_clip(clip, frames_per_clip) for clip in clips):
        filtered = patch_filter.step(frame)
        yield filtered.indices, filtered.patches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the fixture")
    parser.add_argument("--clip", type=Path, action="append", default=[])
    parser.add_argument("--frames-per-clip", type=int, default=13)
    args = parser.parse_args()
    if args.frames_per_clip < 1:
        parser.error("--frames-per-clip must be positive")

    args.output.mkdir(parents=True)
    with (
        (args.output / "decisions.bin").open("wb") as decisions,
        (args.output / "selected.rgb").open("wb") as rgb,
        (args.output / "expected.bin").open("wb") as expected,
        (args.output / "sizes.txt").open("w", encoding="utf-8") as sizes,
    ):
        for indices, patches in cases(args.clip, args.frames_per_clip):
            flags = np.zeros(PATCH_COUNT, dtype=np.uint8)
            for index in indices:
                flags[index] = 1
            decisions.write(flags.tobytes())
            rgb.write(patches.tobytes())

            payload = bytearray(np.packbits(flags, bitorder="little").tobytes())
            for index, patch in zip(indices, patches):
                payload.extend(struct.pack("<H", index))
                payload.extend(patch.tobytes())
            expected.write(payload)
            print(len(payload), file=sizes)

    print(f"Wrote {6 + len(args.clip) * args.frames_per_clip} payloads")


if __name__ == "__main__":
    main()
