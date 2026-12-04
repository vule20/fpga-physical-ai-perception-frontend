import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np


MODELS = Path(__file__).resolve().parents[1] / "models"
with patch.object(sys, "path", [str(MODELS), *sys.path]):
    from patch_filter import PatchFilter, message_bytes


def frame(value=0, side=8):
    return np.full((side, side, 3), value, dtype=np.uint8)


class PatchFilterTests(unittest.TestCase):
    def test_first_frame_is_whole_and_patches_are_row_major(self):
        image = np.arange(8 * 8 * 3, dtype=np.uint8).reshape(8, 8, 3)
        result = PatchFilter(patch=4).step(image)
        self.assertEqual(result.indices.tolist(), [0, 1, 2, 3])
        np.testing.assert_array_equal(result.patches[1], image[0:4, 4:8])
        np.testing.assert_array_equal(result.patches[2], image[4:8, 0:4])

    def test_sends_only_patches_strictly_above_threshold(self):
        filt = PatchFilter(patch=4, threshold=8)
        filt.step(frame(100))
        changed = frame(100)
        changed[0:4, 0:4] = 108  # mean difference equals the threshold
        changed[4:8, 4:8] = 91   # darker, above it
        result = filt.step(changed)
        self.assertEqual(result.indices.tolist(), [3])
        self.assertEqual(result.error.tolist(), [8, 0, 0, 0])

    def test_slow_drift_is_measured_from_the_last_sent_version(self):
        filt = PatchFilter(patch=4, threshold=5)
        filt.step(frame(0))
        sent = [len(filt.step(frame(value)).indices) for value in (2, 4, 6, 8)]
        self.assertEqual(sent, [0, 0, 4, 0])

    def test_refresh_period(self):
        filt = PatchFilter(patch=4, refresh_period=3)
        sent = [len(filt.step(frame(7)).indices) for _ in range(7)]
        self.assertEqual(sent, [4, 0, 0, 4, 0, 0, 4])

    def test_host_copy_built_from_sent_patches_matches_reported_error(self):
        random = np.random.default_rng(1)
        filt, host = PatchFilter(patch=4, threshold=40), None
        for _ in range(5):
            image = random.integers(0, 256, (16, 16, 3), dtype=np.uint8)
            result = filt.step(image)
            if host is None:
                host = np.zeros_like(filt.reference)
            host[result.indices] = result.patches
            error = np.abs(host.astype(np.int16) - filt.split(image)).mean(axis=(1, 2, 3))
            np.testing.assert_allclose(result.error, error)

    def test_message_size_and_bad_input(self):
        # design.md 6.1: 1,024-bit mask, then a u16 index and 768 B per patch.
        self.assertEqual(message_bytes(307, 1024, 16), 128 + 307 * 770)
        with self.assertRaises(ValueError):
            PatchFilter(patch=3).step(frame())
        filt = PatchFilter(patch=4)
        filt.step(frame())
        with self.assertRaises(ValueError):
            filt.step(frame(side=12))


if __name__ == "__main__":
    unittest.main()
