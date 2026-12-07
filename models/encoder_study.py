#!/usr/bin/env python3
"""How much does the patch-change filter move the vision encoder's features?

Encodes sampled DROID frames and the host's filtered reconstruction of them
with the SmolVLM2 vision tower and compares the features. Needs NumPy, OpenCV,
PyTorch and transformers, plus the clips from tools/fetch_droid_clips.py.
Feature distance is a proxy; it does not measure task accuracy.
"""

import argparse
import json
import platform
from pathlib import Path
from typing import NamedTuple

import numpy as np

from patch_filter import PatchFilter, message_bytes


ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT / "data" / "droid-clips"
MANIFEST = ROOT / "tools" / "droid_clips.json"
OUTPUT = ROOT / "models" / "results" / "encoder_sensitivity.json"
MODEL = "HuggingFaceTB/SmolVLM2-500M-Video-Instruct"
REVISION = "4cde9d208e19519c36917aa170fffc7e381aa0ad"
SIDE, PATCH = 512, 16
THRESHOLDS = (2, 4, 8, 16)
PIXEL_LIMIT = 64  # second condition of the "mean or max" rule
REFRESH_THRESHOLD = 4
JPEG_QUALITIES = (90, 50)
ROLES = ("external", "wrist")


class Sent(NamedTuple):
    indices: np.ndarray


class MeanOrMaxFilter(PatchFilter):
    """Also send a patch if any sample differs by more than pixel_limit."""

    def __init__(self, patch, threshold, pixel_limit):
        super().__init__(patch, threshold)
        self.pixel_limit = pixel_limit

    def step(self, frame):
        if self.reference is None:
            return super().step(frame)
        patches = self.split(frame)
        difference = np.abs(patches.astype(np.int16) - self.reference)
        sums = difference.sum(axis=(1, 2, 3), dtype=np.int64)
        changed = ((sums > self.threshold * patches[0].size)
                   | (difference.max(axis=(1, 2, 3)) > self.pixel_limit))
        self.reference[changed] = patches[changed]
        return Sent(np.flatnonzero(changed))


def join(patches, side=SIDE, patch=PATCH):
    """Inverse of PatchFilter.split for a square frame."""
    n = side // patch
    return patches.reshape(n, n, patch, patch, -1).swapaxes(1, 2).reshape(side, side, -1)


def sample_indices(frames, count):
    """count frame numbers spread evenly over 1 .. frames-1."""
    return sorted({int(v) for v in np.linspace(1, frames - 1, count).round()})


def rule_filters():
    """One new filter per rule of the main study."""
    filters = {}
    for t in THRESHOLDS:
        filters[f"mean-{t}"] = PatchFilter(PATCH, t)
        filters[f"meanmax-{t}"] = MeanOrMaxFilter(PATCH, t, PIXEL_LIMIT)
    return filters


def refresh_filters(periods, threshold=REFRESH_THRESHOLD):
    """The mean rule at one threshold with each periodic refresh; 0 is none."""
    return {f"mean-{threshold}-refresh-{n}": PatchFilter(PATCH, threshold, n) for n in periods}


def filter_clip(frames, wanted, filters=None):
    """Run every filter over a clip.

    Return {rule: {index: reconstruction}} for the wanted frames and
    {rule: [patches sent per frame after the first]}.
    """
    filters = filters or rule_filters()
    images = {name: {} for name in filters}
    sent = {name: [] for name in filters}
    for number, frame in enumerate(frames):
        for name, filt in filters.items():
            count = len(filt.step(frame).indices)
            if number:
                sent[name].append(count)
            if number in wanted:
                images[name][number] = join(filt.reference)
    return images, sent


def distances(truth, test):
    """Cosine distance per token and of the mean-pooled vector. (tokens, dim) inputs."""
    def cosine(a, b):
        norm = np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1)
        return np.maximum(0.0, 1.0 - (a * b).sum(axis=-1) / norm)

    return cosine(truth, test), float(cosine(truth.mean(0), test.mean(0)))


def load_encoder():
    import torch
    from transformers import AutoModelForImageTextToText

    model = AutoModelForImageTextToText.from_pretrained(MODEL, revision=REVISION,
                                                        torch_dtype=torch.float32)
    tower = model.model.vision_model.eval()

    def encode(images):
        """BGR uint8 frames -> (frames, tokens, dim) features."""
        batch = np.stack([image[..., ::-1] for image in images]).transpose(0, 3, 1, 2)
        pixels = torch.from_numpy(batch.astype(np.float32) / 127.5 - 1.0)
        with torch.inference_mode():
            return tower(pixels).last_hidden_state.numpy()

    return encode


def read_clip(path):
    import cv2

    video = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, frame = video.read()
        if not ok:
            return frames
        frames.append(cv2.resize(frame, (SIDE, SIDE), interpolation=cv2.INTER_LINEAR))


def study_clip(frames, count, encode, batch=8, filters=None, qualities=JPEG_QUALITIES):
    """Return per-sampled-frame records and per-rule patches-sent lists."""
    import cv2

    wanted = sample_indices(len(frames), count)
    images, sent = filter_clip(frames, set(wanted), filters)
    records = []
    for index in wanted:
        truth = frames[index]
        tests = {name: images[name][index] for name in images}
        tests["previous-frame"] = frames[index - 1]
        for quality in qualities:
            ok, data = cv2.imencode(".jpg", truth, [cv2.IMWRITE_JPEG_QUALITY, quality])
            if not ok:
                raise RuntimeError("JPEG encoding failed")
            tests[f"jpeg-{quality}"] = cv2.imdecode(data, cv2.IMREAD_COLOR)
        stack = [truth, *tests.values()]
        features = np.concatenate([encode(stack[i:i + batch])
                                   for i in range(0, len(stack), batch)])
        record = {"frame": index, "tests": {}}
        for name, feature in zip(tests, features[1:]):
            token, pooled = distances(features[0], feature)
            record["tests"][name] = {
                "pooled": pooled, "token_mean": float(token.mean()),
                "token_p95": float(np.percentile(token, 95)),
                "token_max": float(token.max())}
        records.append(record)
    return records, sent


def spread(values):
    return {"median": float(np.median(values)), "p95": float(np.percentile(values, 95)),
            "max": float(np.max(values))}


def summarize(clips):
    """clips: list of (records, sent) for one camera."""
    records = [r for recs, _ in clips for r in recs]
    total = (SIDE // PATCH) ** 2
    result = {"frames": len(records), "tests": {}}
    for name in records[0]["tests"]:
        entry = {key: spread([r["tests"][name][key] for r in records])
                 for key in records[0]["tests"][name]}
        if name in clips[0][1]:
            sent = np.concatenate([s[name] for _, s in clips])
            entry["changed_fraction"] = float(sent.mean() / total)
            entry["bytes_per_frame"] = float(np.mean(
                [message_bytes(int(n), total, PATCH) for n in sent]))
        result["tests"][name] = entry
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips", type=Path, default=CLIPS)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--refresh", type=int, nargs="+", metavar="PERIOD",
                        help="compare refresh periods at threshold 4 instead of the rules")
    parser.add_argument("--frames-per-clip", type=int, default=34)
    args = parser.parse_args()
    if args.output is None:
        args.output = OUTPUT.with_name("encoder_refresh.json") if args.refresh else OUTPUT

    import cv2
    import torch
    import transformers

    episodes = json.loads(MANIFEST.read_text(encoding="utf-8"))["episodes"]
    encode = load_encoder()
    output = {
        "source": "model run on a host CPU over recorded DROID video; not hardware",
        "model": {"name": MODEL, "revision": REVISION, "part": "vision tower"},
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "opencv": cv2.__version__, "torch": torch.__version__,
                        "transformers": transformers.__version__},
        "settings": {"side": SIDE, "patch": PATCH, "pixel_limit": PIXEL_LIMIT,
                     "frames_per_clip": args.frames_per_clip,
                     "refresh_periods": args.refresh or [0]},
        "cameras": {}, "frames": {},
    }
    for role in ROLES:
        clips = []
        for number, episode in enumerate(episodes):
            frames = read_clip(args.clips / f"{number:02d}_{role}.mp4")
            expected = episode["cameras"][role]["frames"]
            if len(frames) != expected:
                raise ValueError(f"{number:02d}_{role}: read {len(frames)} of {expected} frames")
            if args.refresh:
                clips.append(study_clip(frames, args.frames_per_clip, encode,
                                        filters=refresh_filters(args.refresh), qualities=()))
            else:
                clips.append(study_clip(frames, args.frames_per_clip, encode))
            print(f"{number:02d}_{role}: done", flush=True)
        output["cameras"][role] = summarize(clips)
        output["frames"][role] = [{"clip": number, **record}
                                  for number, (records, _) in enumerate(clips)
                                  for record in records]
    args.output.write_text(json.dumps(output, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
