#!/usr/bin/env python3
"""Prepare a 720p RGB8 replay fixture from one public DROID recording."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen


SOURCE_URL = (
    "https://storage.googleapis.com/gresearch/robotics/droid_raw/1.0.1/"
    "AUTOLab/failure/2023-07-07/Fri_Jul__7_09%3A54%3A51_2023/"
    "recordings/MP4/18026681.mp4?generation=1710756230102198"
)
SOURCE_SHA256 = "26a233d3ec3b206793525e40e98db2ae43d041babd5952d91e741399fd4185bf"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "droid-replay"
WIDTH = 1280
HEIGHT = 720
FPS = 30
FRAME_BYTES = WIDTH * HEIGHT * 3
FRAME_COUNT = 44


def convert(clip, staging):
    if hashlib.sha256(clip.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("DROID clip SHA-256 does not match the pinned source")

    frames = staging / "frames.rgb"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(clip),
            "-map", "0:v:0", "-vf", f"fps={FPS},format=rgb24",
            "-c:v", "rawvideo", "-f", "rawvideo", str(frames),
        ],
        check=True,
    )
    if frames.stat().st_size != FRAME_COUNT * FRAME_BYTES:
        raise ValueError(f"expected {FRAME_COUNT} complete {WIDTH}x{HEIGHT} RGB8 frames")

    with frames.open("rb") as stream:
        checksums = [
            hashlib.sha256(frame).hexdigest()
            for frame in iter(lambda: stream.read(FRAME_BYTES), b"")
        ]

    manifest = {
        "schema_version": 1,
        "width": WIDTH,
        "height": HEIGHT,
        "pixel_format": "RGB8",
        "fps": FPS,
        "frame_count": len(checksums),
        "frame_bytes": FRAME_BYTES,
        "frames_file": frames.name,
        "frame_sha256": checksums,
        "source": {
            "dataset": "DROID",
            "url": SOURCE_URL,
            "sha256": SOURCE_SHA256,
            "license": "CC-BY-4.0",
        },
    }
    (staging / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=DEFAULT_OUTPUT,
        help="new directory for the fixture (default: repo data/droid-replay)",
    )
    parser.add_argument(
        "--clip", type=Path, help="local copy of the pinned DROID MP4 for offline conversion",
    )
    args = parser.parse_args()
    output = args.output_dir.resolve()
    try:
        if output.exists():
            raise FileExistsError(f"output directory already exists: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as temp:
            staging = Path(temp) / "fixture"
            staging.mkdir()
            clip = args.clip
            if clip is None:
                clip = Path(temp) / "source.mp4"
                with urlopen(SOURCE_URL, timeout=30) as response, clip.open("wb") as target:
                    shutil.copyfileobj(response, target)
            convert(clip, staging)
            staging.rename(output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"error: {error}\n")
    print(f"Wrote {FRAME_COUNT} RGB8 frames and manifest to {output}")


if __name__ == "__main__":
    main()
