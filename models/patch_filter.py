"""Reference model of the patch-change filter (docs/design.md section 5.2).

A patch is sent when the mean absolute difference between it and the last
version *sent* is above the threshold. Needs NumPy.
"""

from typing import NamedTuple

import numpy as np


class FilterResult(NamedTuple):
    indices: np.ndarray  # row-major numbers of the patches sent
    patches: np.ndarray  # (len(indices), patch, patch, channels), uint8
    error: np.ndarray    # per patch: mean absolute difference left on the host


def message_bytes(sent, total, patch, channels=3):
    """Size of a patch_set payload: change mask, then index and pixels per patch."""
    return (total + 7) // 8 + sent * (2 + patch * patch * channels)


class PatchFilter:
    """Filter one camera stream, frame by frame.

    The first frame is sent whole. With refresh_period N > 0, frames 0, N,
    2N, ... are sent whole; 0 disables the refresh.
    """

    def __init__(self, patch=16, threshold=8.0, refresh_period=0):
        if patch < 1 or threshold < 0 or refresh_period < 0:
            raise ValueError("patch must be positive; threshold and period not negative")
        self.patch = patch
        self.threshold = threshold
        self.refresh_period = refresh_period
        self.reference = None  # what the host holds, as (patches, patch, patch, channels)
        self._frames = 0

    def split(self, frame):
        """Return an HxWxC uint8 frame as row-major patches."""
        if frame.dtype != np.uint8 or frame.ndim != 3:
            raise ValueError("frame must be an HxWxC uint8 array")
        height, width, channels = frame.shape
        p = self.patch
        if height % p or width % p:
            raise ValueError(f"frame {width}x{height} is not a multiple of patch size {p}")
        grid = frame.reshape(height // p, p, width // p, p, channels)
        return grid.swapaxes(1, 2).reshape(-1, p, p, channels)

    def step(self, frame):
        patches = self.split(frame)
        if self.reference is not None and self.reference.shape != patches.shape:
            raise ValueError("frame size changed within a stream")
        refresh = self.reference is None or (
            self.refresh_period and self._frames % self.refresh_period == 0)
        samples = patches[0].size
        if refresh:
            changed = np.ones(len(patches), dtype=bool)
            sums = np.zeros(len(patches), dtype=np.int64)
            self.reference = patches.copy()
        else:
            difference = np.abs(patches.astype(np.int16) - self.reference)
            sums = difference.sum(axis=(1, 2, 3), dtype=np.int64)
            # Compare sums, not means, so that hardware can match this exactly.
            changed = sums > self.threshold * samples
            self.reference[changed] = patches[changed]
        self._frames += 1
        indices = np.flatnonzero(changed)
        error = np.where(changed, 0, sums) / samples
        return FilterResult(indices, patches[indices].copy(), error)
