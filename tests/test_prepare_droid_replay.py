import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import prepare_droid_replay as replay


class PrepareDroidReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clip = self.root / "clip.mkv"
        self.output = self.root / "fixture"

    def run_cli(self):
        with patch("sys.argv", ["prepare_droid_replay.py", "--clip", str(self.clip),
                                "--output-dir", str(self.output)]):
            replay.main()

    def test_converts_to_packed_rgb_and_hashes_each_frame(self):
        width, height = 8, 4
        red = bytes([255, 0, 0]) * (width * height)
        blue = bytes([0, 0, 255]) * (width * height)
        # Repeat each color twice so 60-to-30 fps sampling should retain one of each.
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pixel_format", "rgb24",
             "-video_size", f"{width}x{height}", "-framerate", "60", "-i", "pipe:0",
             "-c:v", "ffv1", str(self.clip)],
            input=red + red + blue + blue,
            check=True,
        )
        source_sha256 = hashlib.sha256(self.clip.read_bytes()).hexdigest()
        with patch.multiple(replay, SOURCE_SHA256=source_sha256, WIDTH=width, HEIGHT=height,
                            FRAME_BYTES=len(red), FRAME_COUNT=2):
            self.run_cli()

        manifest = json.loads((self.output / "manifest.json").read_text())
        self.assertEqual(manifest["width"], width)
        self.assertEqual(manifest["height"], height)
        self.assertEqual(manifest["pixel_format"], "RGB8")
        self.assertEqual(manifest["fps"], 30)
        self.assertEqual(manifest["frame_count"], 2)
        self.assertEqual(manifest["frame_bytes"], len(red))
        self.assertEqual(manifest["source"]["sha256"], source_sha256)
        self.assertEqual((self.output / manifest["frames_file"]).read_bytes(), red + blue)
        self.assertEqual(manifest["frame_sha256"],
                         [hashlib.sha256(frame).hexdigest() for frame in (red, blue)])

    def test_rejects_wrong_source_without_publishing_fixture(self):
        self.clip.write_bytes(b"corrupt clip")
        with patch("sys.stderr") as stderr, self.assertRaises(SystemExit) as error:
            self.run_cli()

        self.assertEqual(error.exception.code, 1)
        self.assertIn("SHA-256", stderr.write.call_args.args[0])
        self.assertFalse(self.output.exists())

    def test_preserves_existing_output(self):
        self.output.mkdir()
        existing = self.output / "frames.rgb"
        existing.write_bytes(b"existing frames")
        with patch("sys.stderr") as stderr, self.assertRaises(SystemExit) as error:
            self.run_cli()

        self.assertEqual(error.exception.code, 1)
        self.assertIn("already exists", stderr.write.call_args.args[0])
        self.assertEqual(existing.read_bytes(), b"existing frames")
