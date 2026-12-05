# Encoder sensitivity to the patch-change filter

Model run on a host CPU, not hardware (2026-12-05). Python 3.11.10,
NumPy 2.4.6, OpenCV 4.11.0, PyTorch 2.7.1+cu126,
transformers 4.57.6. Encoder: vision tower of
`HuggingFaceTB/SmolVLM2-500M-Video-Instruct`, revision `4cde9d208e19519c36917aa170fffc7e381aa0ad`. Data: 34 evenly
spaced frames from each of the 15 episodes pinned in `tools/droid_clips.json`
(DROID, CC BY 4.0), 510 per camera. Per-frame values are in
[`encoder_sensitivity.json`](encoder_sensitivity.json).

**Feature similarity is a proxy. Nothing here shows task accuracy**, policy
actions or success.

## Recommendation

**Keep the mean-difference rule, patch 16, default threshold 4, and refresh
every 30 frames** (see [Periodic refresh](#periodic-refresh)).

- At threshold 4 the median token-mean distance is 0.042 (external) and 0.054
  (wrist), below JPEG quality 50 (0.073 and 0.065) and above quality 90 (0.017
  on both).
- Threshold 8 moves the wrist camera too far: 0.118, further from the true
  frame than simply reusing the previous true frame (0.082).
- Threshold 2 is close to JPEG 90 but sends about 1.9 times (external) and 1.4
  times (wrist) the bytes of threshold 4.
- The mean-or-maximum rule (also send if any sample differs by more than
  64) is not worth adding on this evidence. At threshold 4 it changes
  little. At 8 and 16 it helps, mostly on the external camera, but it also
  sends more. Interpolating between mean thresholds to equal bytes (not
  measured), the advantage is small, and smallest on the wrist camera.

## Caveats on the recommendation

- **The external camera is worse than a stale frame.** At threshold 4 its
  median token-mean distance (0.042) is about twice that of the previous true
  frame (0.020), and even threshold 2 only matches it. This is without
  refresh; a refresh every 30 frames brings it to 0.023.
- Single tokens move a lot at every setting: the largest per-token distance in
  a frame has a median near 0.8 at threshold 4, and 0.4 to 0.5 even for JPEG
  90. The tables therefore give the mean and 95th percentile over tokens; the
  per-token maximum is in the JSON.
- No packet loss. The rule and threshold comparisons use no periodic refresh.
- Frames are stretched to 512x512 as the front-end does. LeRobot pads to keep
  the aspect ratio.
- `lerobot/smolvla_base` was not trained on DROID, and only the vision tower is
  run, not the connector or the policy.
- The 64 pixel limit is the only second condition tried.

## Periodic refresh

A second run (same encoder, versions and frames) sent the whole frame every N
frames at threshold 4. Per-frame values are in
[`encoder_refresh.json`](encoder_refresh.json). Cells are median / p95 / worst
over frames; bytes include the refresh frames.

| Camera | Refresh every | Patches sent % | kB per frame | Token mean | Token p95 |
| --- | --- | ---: | ---: | --- | --- |
| external | none | 11.2 | 88.2 | 0.042 / 0.053 / 0.064 | 0.152 / 0.202 / 0.273 |
| external | 15 | 16.4 | 129.2 | 0.019 / 0.029 / 0.050 | 0.070 / 0.106 / 0.224 |
| external | 30 | 13.6 | 107.4 | 0.023 / 0.036 / 0.056 | 0.084 / 0.135 / 0.231 |
| external | 150 | 11.6 | 91.5 | 0.032 / 0.050 / 0.057 | 0.117 / 0.188 / 0.231 |
| external | previous true frame | - | - | 0.020 / 0.054 / 0.151 | 0.086 / 0.245 / 0.664 |
| wrist | none | 36.9 | 290.7 | 0.054 / 0.085 / 0.123 | 0.202 / 0.302 / 0.399 |
| wrist | 15 | 40.2 | 317.4 | 0.037 / 0.067 / 0.096 | 0.146 / 0.249 / 0.317 |
| wrist | 30 | 38.5 | 303.8 | 0.042 / 0.075 / 0.115 | 0.165 / 0.275 / 0.379 |
| wrist | 150 | 37.1 | 293.0 | 0.051 / 0.082 / 0.123 | 0.192 / 0.299 / 0.399 |
| wrist | previous true frame | - | - | 0.082 / 0.189 / 0.268 | 0.307 / 0.619 / 0.726 |

- Every 30 frames lowers the external camera's median from 0.042 to 0.023 for
  22% more bytes, and the wrist camera's from 0.054 to 0.042 for 5% more.
- It is the cheaper way there: mean threshold 2 without refresh reaches 0.020
  on the external camera at 168 kB, against 107 kB here.
- Every 15 frames goes further (0.019 and 0.037) but costs 46% more bytes than
  no refresh on the external camera.
- Every 150 frames helps less (0.032 and 0.051). The error returns within a
  small part of the period: on the external camera the median is 0.028 in the
  first third after a refresh and 0.034 to 0.036 later.
- A refresh is a 786 kB burst. Its effect on pacing, loss and latency has not
  been measured.
- The period counts frames. These clips have unverified frame timing (see
  [tools/README.md](../../tools/README.md)), so 30 frames is not a known time.
- The sampled frames include some refresh frames, where the distance is 0.

## Worst cases

Frames with the largest token-mean distance, inspected by eye. Clips are
numbered as in the manifest. Images are not committed.

| Camera, clip, frame | Rule | Token mean | What is visible |
| --- | --- | ---: | --- |
| external 11, 161 | mean-4 | 0.064 | Speckles and edge remnants left on the wall beside the moved arm |
| external 4, 363 | mean-4 | 0.063 | Small remnants on the curtain beside the arm |
| wrist 3, 259 | mean-4 | 0.123 | Block seams across the plain background and inside the mug |
| wrist 11, 332 | mean-4 | 0.115 | Block seams across the background and the box |

## Results

Cosine distance between features of the true frame and the test image, 0 for
identical. Each cell is **median / p95 / worst over frames**. *Pooled* compares
the mean of the 1,024 tokens. *Token mean* and *token p95* are taken over the
tokens of a frame first. `mean-T` is the current rule at threshold T;
`meanmax-T` adds the maximum condition. Patches sent and bytes are over every
frame of the clips except the first of each; the features are from the sampled
frames.

### External camera, 510 frames

| Test | Patches sent % | kB per frame | Pooled | Token mean | Token p95 |
| --- | ---: | ---: | --- | --- | --- |
| mean-2 | 21.3 | 168.2 | 0.0003 / 0.0008 / 0.0019 | 0.019 / 0.030 / 0.036 | 0.072 / 0.111 / 0.172 |
| mean-4 | 11.2 | 88.2 | 0.0011 / 0.0019 / 0.0031 | 0.042 / 0.053 / 0.064 | 0.152 / 0.202 / 0.273 |
| mean-8 | 6.2 | 49.4 | 0.0021 / 0.0040 / 0.0060 | 0.065 / 0.081 / 0.106 | 0.239 / 0.347 / 0.427 |
| mean-16 | 3.5 | 27.4 | 0.0040 / 0.0079 / 0.0136 | 0.093 / 0.119 / 0.149 | 0.356 / 0.480 / 0.577 |
| meanmax-2 | 21.4 | 168.5 | 0.0003 / 0.0008 / 0.0018 | 0.019 / 0.030 / 0.035 | 0.072 / 0.113 / 0.172 |
| meanmax-4 | 11.4 | 90.2 | 0.0010 / 0.0018 / 0.0029 | 0.039 / 0.051 / 0.057 | 0.141 / 0.192 / 0.228 |
| meanmax-8 | 7.5 | 59.3 | 0.0016 / 0.0027 / 0.0042 | 0.054 / 0.067 / 0.078 | 0.198 / 0.276 / 0.336 |
| meanmax-16 | 6.6 | 51.8 | 0.0020 / 0.0042 / 0.0087 | 0.062 / 0.083 / 0.096 | 0.231 / 0.327 / 0.426 |
| previous-frame | - | - | 0.0006 / 0.0024 / 0.0103 | 0.020 / 0.054 / 0.151 | 0.086 / 0.245 / 0.664 |
| jpeg-90 | - | - | 0.0006 / 0.0010 / 0.0018 | 0.017 / 0.022 / 0.026 | 0.059 / 0.078 / 0.098 |
| jpeg-50 | - | - | 0.0037 / 0.0071 / 0.0101 | 0.073 / 0.095 / 0.107 | 0.253 / 0.323 / 0.374 |

### Wrist camera, 510 frames

| Test | Patches sent % | kB per frame | Pooled | Token mean | Token p95 |
| --- | ---: | ---: | --- | --- | --- |
| mean-2 | 52.8 | 416.6 | 0.0004 / 0.0013 / 0.0025 | 0.019 / 0.036 / 0.044 | 0.075 / 0.136 / 0.203 |
| mean-4 | 36.9 | 290.7 | 0.0017 / 0.0054 / 0.0103 | 0.054 / 0.085 / 0.123 | 0.202 / 0.302 / 0.399 |
| mean-8 | 21.5 | 169.5 | 0.0060 / 0.0184 / 0.0422 | 0.118 / 0.171 / 0.220 | 0.408 / 0.531 / 0.630 |
| mean-16 | 12.3 | 96.9 | 0.0175 / 0.0404 / 0.0680 | 0.202 / 0.265 / 0.306 | 0.592 / 0.683 / 0.721 |
| meanmax-2 | 52.8 | 416.7 | 0.0004 / 0.0011 / 0.0025 | 0.019 / 0.035 / 0.044 | 0.074 / 0.136 / 0.203 |
| meanmax-4 | 37.0 | 292.0 | 0.0016 / 0.0046 / 0.0083 | 0.051 / 0.080 / 0.114 | 0.195 / 0.284 / 0.388 |
| meanmax-8 | 22.4 | 176.9 | 0.0050 / 0.0150 / 0.0288 | 0.106 / 0.159 / 0.192 | 0.383 / 0.504 / 0.581 |
| meanmax-16 | 15.6 | 122.9 | 0.0114 / 0.0309 / 0.0493 | 0.165 / 0.234 / 0.264 | 0.527 / 0.635 / 0.687 |
| previous-frame | - | - | 0.0029 / 0.0102 / 0.0198 | 0.082 / 0.189 / 0.268 | 0.307 / 0.619 / 0.726 |
| jpeg-90 | - | - | 0.0006 / 0.0013 / 0.0031 | 0.017 / 0.024 / 0.036 | 0.057 / 0.083 / 0.127 |
| jpeg-50 | - | - | 0.0042 / 0.0074 / 0.0109 | 0.065 / 0.090 / 0.125 | 0.210 / 0.287 / 0.389 |

## Reproduce

```sh
python3 tools/fetch_droid_clips.py
python3 models/encoder_study.py
python3 models/encoder_study.py --refresh 0 15 30 150
```

The first study run downloads the encoder on first use and took about 1.5 hours
on a Core i7-14700 CPU.
