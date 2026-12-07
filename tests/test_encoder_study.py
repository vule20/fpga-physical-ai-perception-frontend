import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "models"), *sys.path]):
    import encoder_study as study


class EncoderStudyTests(unittest.TestCase):
    def test_mean_or_max_sends_a_thin_change_that_mean_alone_keeps_back(self):
        first = np.zeros((study.SIDE, study.SIDE, 3), np.uint8)
        second = first.copy()
        second[0, 0] = 200  # one pixel: patch mean 2.3, maximum 200
        images, sent = study.filter_clip([first, second], {1})
        self.assertEqual(sent["mean-4"], [0])
        self.assertEqual(sent["meanmax-4"], [1])
        np.testing.assert_array_equal(images["mean-4"][1], first)
        np.testing.assert_array_equal(images["meanmax-4"][1], second)

    def test_refresh_clears_a_change_the_threshold_keeps_back(self):
        first = np.zeros((study.SIDE, study.SIDE, 3), np.uint8)
        later = first + 3  # below the threshold, so only a refresh sends it
        images, sent = study.filter_clip([first, later, later], {2},
                                         study.refresh_filters([0, 2]))
        np.testing.assert_array_equal(images["mean-4-refresh-0"][2], first)
        np.testing.assert_array_equal(images["mean-4-refresh-2"][2], later)
        self.assertEqual(sent["mean-4-refresh-2"], [0, 1024])

    def test_join_inverts_split(self):
        frame = np.random.default_rng(0).integers(0, 256, (64, 64, 3), np.uint8)
        patches = study.PatchFilter(16).split(frame)
        np.testing.assert_array_equal(study.join(patches, 64, 16), frame)

    def test_distances(self):
        features = np.array([[1.0, 0.0], [0.0, 1.0]])
        token, pooled = study.distances(features, features[::-1])
        np.testing.assert_allclose(token, [1.0, 1.0])
        self.assertAlmostEqual(pooled, 0.0)

    def test_samples_skip_the_first_frame_and_include_the_last(self):
        indices = study.sample_indices(100, 5)
        self.assertEqual((indices[0], indices[-1], len(indices)), (1, 99, 5))


if __name__ == "__main__":
    unittest.main()
