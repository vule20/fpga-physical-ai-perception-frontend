import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np


MODELS = Path(__file__).resolve().parents[1] / "models"
with patch.object(sys, "path", [str(MODELS), *sys.path]):
    import patch_study


class SummaryTests(unittest.TestCase):
    def test_pools_fractions_bytes_and_errors(self):
        def frame(value, corner=None):
            image = np.full((32, 32, 3), value, dtype=np.uint8)
            if corner is not None:
                image[:16, :16] = corner
            return image

        # Four patches: all sent first, then one changes, then a small drift.
        stream = patch_study.run_stream(
            [frame(0), frame(0, corner=100), frame(4, corner=100)], 16, 8, 0)
        self.assertEqual(stream["sent"], [4, 1, 0])
        result = patch_study.summarize([stream], 16)
        self.assertEqual(result["changed_fraction"]["mean"], 0.125)
        self.assertEqual(result["bytes_per_frame"]["max"], 1 + 4 * 770)
        self.assertEqual(result["patch_error"], {"mean": 1.5, "p99": 4.0, "max": 4.0})
        self.assertEqual(result["worst_pixel_error"]["max"], 4)
        self.assertEqual(result["raw_bytes"], 786432)


if __name__ == "__main__":
    unittest.main()
