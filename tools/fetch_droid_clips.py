#!/usr/bin/env python3
"""Download the pinned DROID clips listed in droid_clips.json and verify them."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen


MANIFEST = Path(__file__).resolve().with_name("droid_clips.json")
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "droid-clips"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(clip, target):
    """Make target hold the pinned clip. Return False if it already did."""
    if target.is_file() and sha256(target) == clip["sha256"]:
        return False
    # Download beside the target so that a partial file never takes its name.
    handle, name = tempfile.mkstemp(dir=target.parent, suffix=".part")
    partial = Path(name)
    try:
        digest, size = hashlib.sha256(), 0
        with os.fdopen(handle, "wb") as out, urlopen(clip["url"], timeout=60) as response:
            while block := response.read(1 << 20):
                size += len(block)
                if size > clip["bytes"]:
                    break
                digest.update(block)
                out.write(block)
        if size != clip["bytes"] or digest.hexdigest() != clip["sha256"]:
            raise ValueError(f"{target.name}: size or SHA-256 differs from the manifest")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args(argv)
    try:
        episodes = json.loads(args.manifest.read_text(encoding="utf-8"))["episodes"]
        args.output_dir.mkdir(parents=True, exist_ok=True)
        downloaded = total = 0
        for number, episode in enumerate(episodes):
            for role, clip in sorted(episode["cameras"].items()):
                # File names come from the position, never from remote text.
                if role not in ("external", "wrist"):
                    raise ValueError("unknown camera role in the manifest")
                target = args.output_dir / f"{number:02d}_{role}.mp4"
                downloaded += fetch(clip, target)
                total += 1
                print(f"{target.name}: verified", flush=True)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"error: {error}\n")
    print(f"{total} clips in {args.output_dir}, {downloaded} downloaded now")


if __name__ == "__main__":
    main()
