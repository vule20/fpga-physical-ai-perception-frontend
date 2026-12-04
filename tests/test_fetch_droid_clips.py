import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[1] / "tools"
with patch.object(sys, "path", [str(TOOLS), *sys.path]):
    import fetch_droid_clips as tool


class FetchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "source.mp4"
        self.source.write_bytes(b"clip bytes")
        self.out = self.root / "out"

    def run_tool(self, **override):
        clip = {"url": self.source.as_uri(), "bytes": 10,
                "sha256": hashlib.sha256(b"clip bytes").hexdigest(), **override}
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"episodes": [{"cameras": {"wrist": clip}}]}))
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            tool.main(["--manifest", str(manifest), "--output-dir", str(self.out)])
        return text.getvalue()

    def test_downloads_once_then_reuses_and_repairs(self):
        self.assertIn("1 downloaded", self.run_tool())
        self.assertIn("0 downloaded", self.run_tool())
        (self.out / "00_wrist.mp4").write_bytes(b"damaged")
        self.assertIn("1 downloaded", self.run_tool())
        self.assertEqual((self.out / "00_wrist.mp4").read_bytes(), b"clip bytes")

    def test_wrong_content_or_size_leaves_nothing(self):
        for override in ({"sha256": "0" * 64}, {"bytes": 9}, {"bytes": 11}):
            with self.subTest(override=override), self.assertRaises(SystemExit) as exit_info:
                self.run_tool(**override)
            self.assertEqual(exit_info.exception.code, 1)
            self.assertEqual(list(self.out.iterdir()), [])

    def test_pinned_manifest_covers_the_study(self):
        episodes = json.loads(tool.MANIFEST.read_text())["episodes"]
        self.assertGreaterEqual(len(episodes), 10)
        for role in ("external", "wrist"):
            clips = [episode["cameras"][role] for episode in episodes]
            self.assertGreaterEqual(sum(clip["frames"] for clip in clips), 5000)
            for clip in clips:
                self.assertRegex(clip["url"], r"^https://storage\.googleapis\.com/gresearch/"
                                              r"robotics/droid_raw/1\.0\.1/.+\?generation=\d+$")
                self.assertRegex(clip["sha256"], r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
