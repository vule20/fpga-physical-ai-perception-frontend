# Patch-change reduction on DROID

Host model results (2026-12-03), not hardware. Python 3.11.10, NumPy
2.4.6, OpenCV 4.11.0. Data: the 15 episodes pinned in
`tools/droid_clips.json` (DROID, CC BY 4.0): 5,672 external and 5,673 wrist
frames. All settings are in [`patch_change.json`](patch_change.json).

![Patches sent and data reduction against threshold](patch_change.png)

## Findings

1. **The two cameras differ widely.** At threshold 8 the external camera sends
   6.2% of patches on average and the wrist camera 21.5%.
2. **The wrist camera saves little at low thresholds**: at threshold 2 more
   than half of its patches change.
3. **Episodes vary.** At threshold 8 the per-episode mean ranges from
   2.8% to 12.7% (external) and 11.1% to 36.0% (wrist).
4. **The error bound is weak.** Without loss, no patch's mean error exceeds the
   threshold, but single pixels can be far off. At threshold 8 the worst pixel
   of the median frame is wrong by 192 (external) and 150 (wrist) out of 255.
   Averaging over 768 samples can hide a thin edge or a small object.
5. **Patch size 14 against 16 changes little** at the thresholds compared. It
   uses a 504x504 frame, and its reduction is against that raw size.
6. **Periodic refresh costs reduction.** It does not tighten the error bound,
   which already holds without loss; its use is recovery after lost packets.

## Defaults

Provisional: **patch 16, threshold 4, refresh every 30 frames.** Patch 16 is
the encoder's. Threshold and refresh are a cautious middle choice, not a tested
optimum: nothing here measures what the model loses. Settle them with a task
accuracy study.
The [encoder sensitivity study](encoder_sensitivity.md) supports these values
by a feature-distance proxy; the refresh period was 150 before it.

## Results

Fractions, errors and worst pixels leave out each episode's first frame, which
is always sent whole. Bytes and reduction include it. A message is a mask, then
a 2-byte index and the pixels per changed patch (design.md 6.1). Raw frames are
786,432 B at 512x512 and 762,048 B at 504x504. kB is 1,000 B.

### Patch 16, no refresh

| Patch | Threshold | Refresh | Camera | Changed %: mean / median / p95 / max | kB per frame, mean | Reduction | Patch error: mean / p99 / max | Worst pixel: median frame / max |
| ---: | ---: | ---: | --- | --- | ---: | ---: | --- | --- |
| 16 | 1 | 0 | external | 40.0 / 37.7 / 80.1 / 99.0 | 316.6 | 2.5x | 0.39 / 1.0 / 1.0 | 32 / 147 |
| 16 | 1 | 0 | wrist | 67.9 / 78.2 / 93.8 / 99.8 | 536.5 | 1.5x | 0.20 / 1.0 / 1.0 | 20 / 96 |
| 16 | 2 | 0 | external | 21.3 / 18.1 / 51.1 / 96.1 | 169.9 | 4.6x | 1.03 / 2.0 / 2.0 | 74 / 199 |
| 16 | 2 | 0 | wrist | 52.8 / 60.0 / 85.0 / 95.8 | 417.5 | 1.9x | 0.58 / 2.0 / 2.0 | 46 / 189 |
| 16 | 3 | 0 | external | 14.5 / 11.8 / 38.2 / 91.1 | 116.4 | 6.8x | 1.52 / 2.9 / 3.0 | 112 / 227 |
| 16 | 3 | 0 | wrist | 43.6 / 47.7 / 78.1 / 91.0 | 345.4 | 2.3x | 0.99 / 2.9 / 3.0 | 77 / 210 |
| 16 | 4 | 0 | external | 11.2 / 9.0 / 30.9 / 85.7 | 90.0 | 8.7x | 1.89 / 3.9 / 4.0 | 153 / 238 |
| 16 | 4 | 0 | wrist | 36.9 / 38.9 / 70.0 / 85.4 | 292.0 | 2.7x | 1.42 / 3.9 / 4.0 | 102 / 233 |
| 16 | 6 | 0 | external | 7.9 / 6.5 / 22.9 / 75.2 | 64.2 | 12.3x | 2.45 / 5.7 / 6.0 | 178 / 243 |
| 16 | 6 | 0 | wrist | 27.3 / 27.1 / 55.0 / 78.9 | 216.6 | 3.6x | 2.35 / 5.9 / 6.0 | 133 / 237 |
| 16 | 8 | 0 | external | 6.2 / 5.1 / 18.4 / 62.0 | 51.3 | 15.3x | 2.88 / 7.6 / 8.0 | 192 / 251 |
| 16 | 8 | 0 | wrist | 21.5 / 20.2 / 46.4 / 72.9 | 171.1 | 4.6x | 3.27 / 7.8 / 8.0 | 150 / 247 |
| 16 | 12 | 0 | external | 4.5 / 3.4 / 13.7 / 39.1 | 37.4 | 21.0x | 3.68 / 11.3 / 12.0 | 213 / 252 |
| 16 | 12 | 0 | wrist | 15.5 / 13.4 / 38.3 / 62.6 | 124.3 | 6.3x | 4.89 / 11.7 / 12.0 | 170 / 251 |
| 16 | 16 | 0 | external | 3.5 / 2.5 / 10.7 / 36.3 | 29.4 | 26.7x | 4.36 / 15.0 / 16.0 | 222 / 252 |
| 16 | 16 | 0 | wrist | 12.3 / 10.1 / 32.7 / 55.7 | 98.7 | 8.0x | 6.41 / 15.6 / 16.0 | 184 / 251 |
| 16 | 24 | 0 | external | 2.3 / 1.5 / 7.4 / 30.0 | 20.3 | 38.8x | 5.45 / 22.3 / 24.0 | 233 / 254 |
| 16 | 24 | 0 | wrist | 8.4 / 6.5 / 24.6 / 46.8 | 68.4 | 11.5x | 9.36 / 23.3 / 24.0 | 199 / 255 |

### Refresh period

| Patch | Threshold | Refresh | Camera | Changed %: mean / median / p95 / max | kB per frame, mean | Reduction | Patch error: mean / p99 / max | Worst pixel: median frame / max |
| ---: | ---: | ---: | --- | --- | ---: | ---: | --- | --- |
| 16 | 4 | 30 | external | 13.6 / 8.9 / 37.5 / 100.0 | 109.2 | 7.2x | 1.33 / 3.8 / 4.0 | 123 / 237 |
| 16 | 4 | 30 | wrist | 38.5 / 39.7 / 75.0 / 100.0 | 305.0 | 2.6x | 1.24 / 3.9 / 4.0 | 95 / 210 |
| 16 | 4 | 150 | external | 11.6 / 9.0 / 31.3 / 100.0 | 93.3 | 8.4x | 1.69 / 3.8 / 4.0 | 138 / 237 |
| 16 | 4 | 150 | wrist | 37.1 / 39.0 / 70.9 / 100.0 | 294.3 | 2.7x | 1.38 / 3.9 / 4.0 | 99 / 233 |
| 16 | 8 | 30 | external | 9.0 / 5.1 / 25.1 / 100.0 | 73.4 | 10.7x | 1.77 / 7.3 / 8.0 | 170 / 246 |
| 16 | 8 | 30 | wrist | 23.6 / 20.5 / 52.9 / 100.0 | 187.8 | 4.2x | 2.70 / 7.8 / 8.0 | 144 / 247 |
| 16 | 8 | 150 | external | 6.7 / 5.0 / 19.2 / 100.0 | 55.1 | 14.3x | 2.42 / 7.5 / 8.0 | 188 / 251 |
| 16 | 8 | 150 | wrist | 21.9 / 20.3 / 47.0 / 100.0 | 174.2 | 4.5x | 3.14 / 7.8 / 8.0 | 148 / 247 |

### Patch 14

| Patch | Threshold | Refresh | Camera | Changed %: mean / median / p95 / max | kB per frame, mean | Reduction | Patch error: mean / p99 / max | Worst pixel: median frame / max |
| ---: | ---: | ---: | --- | --- | ---: | ---: | --- | --- |
| 14 | 4 | 0 | external | 11.0 / 8.9 / 30.0 / 85.2 | 86.3 | 8.8x | 1.88 / 3.9 / 4.0 | 139 / 235 |
| 14 | 4 | 0 | wrist | 36.2 / 38.1 / 68.9 / 85.2 | 278.1 | 2.7x | 1.43 / 3.9 / 4.0 | 95 / 193 |
| 14 | 8 | 0 | external | 6.1 / 5.0 / 18.1 / 61.2 | 49.1 | 15.5x | 2.87 / 7.6 / 8.0 | 187 / 249 |
| 14 | 8 | 0 | wrist | 21.0 / 19.8 / 45.3 / 72.1 | 162.7 | 4.7x | 3.25 / 7.8 / 8.0 | 144 / 252 |

## Encoder patch size

SmolVLA's configuration (`lerobot/smolvla_base`, revision `5e8d12a`) names
`HuggingFaceTB/SmolVLM2-500M-Video-Instruct` as its vision-language model,
whose `vision_config` (revision `4cde9d2`) has `patch_size` 16 and `image_size`
512. SmolVLA also sets `resize_imgs_with_padding` to 512x512, which keeps the
aspect ratio and pads. This pipeline and this study stretch 16:9 frames to a
square. Padding was not measured here.

## Limits

- DROID MP4s hold about one frame per control step (DROID reports 15 Hz). At a
  higher camera rate the change between frames would probably be smaller. Not
  measured.
- The video is lossy H.264. Compression noise counts as change, especially at
  thresholds 1 to 3; a raw camera has different noise.
- Fifteen successful episodes from eight labs, not a random sample.
- One wrist clip is 672x376 and is scaled up.
- Patch error statistics cover all patches, including sent ones (error 0).
- No packet loss, task accuracy or hardware timing.

## Reproduce

```sh
python3 tools/fetch_droid_clips.py
python3 models/patch_study.py      # about 7 minutes with 14 workers
python3 models/patch_plot.py       # Matplotlib 3.10.8
```
