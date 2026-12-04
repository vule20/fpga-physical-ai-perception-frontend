#!/usr/bin/env python3
"""Sweep the patch-change filter over the pinned DROID clips.

Needs NumPy and OpenCV, plus the clips from tools/fetch_droid_clips.py.
"""

import argparse
import json
import multiprocessing
import platform
from pathlib import Path

import numpy as np

from patch_filter import PatchFilter, message_bytes


ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT / "data" / "droid-clips"
OUTPUT = ROOT / "models" / "results" / "patch_change.json"
MANIFEST = ROOT / "tools" / "droid_clips.json"
# Frame side per patch size: 512 is the encoder input; 504 is the nearest multiple of 14.
SIDES = {16: 512, 14: 504}
THRESHOLDS = (1, 2, 3, 4, 6, 8, 12, 16, 24)
REFRESH_PERIODS = (0, 30, 150)


def run_stream(frames, patch, threshold, refresh_period):
    """Filter one clip. Return per-frame records and a histogram of error sums."""
    filt = PatchFilter(patch, threshold, refresh_period)
    samples = patch * patch * 3
    histogram = np.zeros(samples * 255 + 1, dtype=np.int64)
    sent, worst_pixel = [], []
    for number, frame in enumerate(frames):
        result = filt.step(frame)
        sent.append(len(result.indices))
        if number:  # the first frame is always sent whole
            sums = np.rint(result.error * samples).astype(np.int64)
            histogram += np.bincount(sums, minlength=len(histogram))
            truth = filt.split(frame)
            worst_pixel.append(int((np.maximum(truth, filt.reference)
                                    - np.minimum(truth, filt.reference)).max()))
    return {"total": len(result.error), "sent": sent, "worst_pixel": worst_pixel,
            "histogram": histogram}


def summarize(streams, patch):
    """Pool the clips of one camera role for one setting.

    Fractions and errors leave out each clip's first frame. Byte counts keep
    it, because it is part of the real cost.
    """
    total = streams[0]["total"]
    side = SIDES[patch]
    raw = side * side * 3
    all_sent = np.concatenate([s["sent"] for s in streams])
    steady = np.concatenate([s["sent"][1:] for s in streams]) / total
    sizes = np.array([message_bytes(int(n), total, patch) for n in all_sent])
    histogram = sum(s["histogram"] for s in streams)
    cumulative = np.cumsum(histogram)
    scale = patch * patch * 3
    worst = np.concatenate([s["worst_pixel"] for s in streams])
    per_clip = [float(np.mean(s["sent"][1:])) / total for s in streams]
    return {
        "frames": len(all_sent),
        "changed_fraction": {
            "mean": float(steady.mean()), "median": float(np.median(steady)),
            "p95": float(np.percentile(steady, 95)), "max": float(steady.max()),
            "clip_mean_min": min(per_clip), "clip_mean_max": max(per_clip)},
        "bytes_per_frame": {
            "mean": float(sizes.mean()), "median": float(np.median(sizes)),
            "p95": float(np.percentile(sizes, 95)), "max": int(sizes.max())},
        "raw_bytes": raw,
        "reduction": float(raw / sizes.mean()),
        "patch_error": {
            "mean": float(np.arange(len(histogram)) @ histogram / cumulative[-1] / scale),
            "p99": float(np.searchsorted(cumulative, 0.99 * cumulative[-1]) / scale),
            "max": float(np.flatnonzero(histogram)[-1] / scale)},
        "worst_pixel_error": {"median_frame": float(np.median(worst)), "max": int(worst.max())},
    }


def read_clip(path, side):
    import cv2

    video = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, frame = video.read()
        if not ok:
            return frames
        frames.append(cv2.resize(frame, (side, side), interpolation=cv2.INTER_LINEAR))


def process_clip(job):
    path, expected_frames = job
    results = {}
    for patch, side in SIDES.items():
        frames = read_clip(path, side)
        if len(frames) != expected_frames:
            raise ValueError(f"{path.name}: read {len(frames)} frames, expected {expected_frames}")
        for refresh in REFRESH_PERIODS:
            for threshold in THRESHOLDS:
                results[patch, threshold, refresh] = run_stream(frames, patch, threshold, refresh)
    print(f"{path.name}: done", flush=True)
    return results


def main():
    import cv2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips", type=Path, default=CLIPS)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    episodes = json.loads(MANIFEST.read_text(encoding="utf-8"))["episodes"]
    roles = ("external", "wrist")
    jobs = [(args.clips / f"{number:02d}_{role}.mp4", episode["cameras"][role]["frames"])
            for role in roles for number, episode in enumerate(episodes)]
    missing = [path.name for path, _ in jobs if not path.is_file()]
    if missing:
        parser.error(f"{len(missing)} clips missing; run tools/fetch_droid_clips.py")
    with multiprocessing.Pool(args.workers) as pool:
        clips = pool.map(process_clip, jobs, chunksize=1)

    settings = []
    for key in clips[0]:
        patch, threshold, refresh = key
        entry = {"patch": patch, "side": SIDES[patch], "threshold": threshold,
                 "refresh_period": refresh}
        for position, role in enumerate(roles):
            chosen = clips[position * len(episodes):(position + 1) * len(episodes)]
            entry[role] = summarize([clip[key] for clip in chosen], patch)
        settings.append(entry)
    output = {
        "source": "model run on a host over recorded DROID video; not hardware",
        "data": {"manifest": "tools/droid_clips.json", "episodes": len(episodes)},
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "opencv": cv2.__version__},
        "resize": "OpenCV INTER_LINEAR, aspect ratio not preserved",
        "settings": settings,
    }
    args.output.write_text(json.dumps(output, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
