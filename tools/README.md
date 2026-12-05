# DROID replay fixture

From the repository root, run the fixture tool with Python 3 and FFmpeg on
`PATH`.

```sh
python3 tools/prepare_droid_replay.py
```

The tool can run from any directory and defaults to `data/droid-replay/` in
the repository. Use `--output-dir` to write to a different new directory.
The download is under 1 MB, and the raw fixture uses about 116 MiB. Use
`--clip PATH` to convert a locally saved copy of the same MP4 offline. The
tool verifies the source SHA-256 for both inputs and refuses to overwrite an
existing output directory.

`frames.rgb` holds 44 consecutive 1280×720 RGB8 frames, sampled at 30 fps
from a 60 fps MP4. The tool converts the decoded pixels to RGB and keeps the
source spatial resolution. Each pixel has three interleaved bytes (R, G, B),
and pixels are stored in row-major order with no padding or frame headers.
`manifest.json` records the source, dimensions, frame rate, format and frame
size. Entry `i` in `frame_sha256` hashes the `frame_bytes` bytes starting at
offset `i * frame_bytes` in the raw file. Use that checksum to verify frame
readback. If consumers need identical bytes, share one generated fixture and
its manifest because decoder or color conversion differences can change the
output across FFmpeg builds.

The recording is from the DROID dataset by Khazatsky et al., *DROID: A
Large-Scale In-The-Wild Robot Manipulation Dataset*. The [dataset paper](https://autolab.berkeley.edu/assets/publications/media/2024-RSS-DROID.pdf)
identifies the release as [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The downloader uses the public `droid_raw/1.0.1` release and pins the object
generation and SHA-256 for the AUTOLab clip from `2023-07-07 09:54:51`, camera
`18026681`. Keep the attribution with any shared derivatives. The repository
ignores the default output directory.

## DROID clips for the patch-change study

```sh
python3 tools/fetch_droid_clips.py
```

This downloads the clips pinned in `droid_clips.json` (about 232 MB) to
`data/droid-clips/` and checks each size and SHA-256. Files that already match
are kept. The set holds 15 successful episodes from several labs, each with a
fixed external camera (5,672 frames in total) and the wrist camera (5,673).
The data is DROID, CC BY 4.0; keep the attribution above.

Selection (2026-12-03): labs in bucket order, up to two successful episodes
each, in date and name order, with at least 300 trajectory steps and both
camera files. Labs where none was found within the first 60 episodes are not
represented, so the set is not a random sample of DROID.

Frame counts equal the trajectory steps minus one (one clip has one frame
fewer), although the files are tagged 56 or 60 fps. Treat each stored frame as one control step
and do not resample by the tagged rate. DROID reports 15 Hz collection; the
real time between these frames has not been checked here. All clips are
1280x720 except one wrist clip at 672x376.

## PL clock offset and latency

`clock_offset.py` relates the board's PL counter to this host's clock and
reports capture-to-host latency. See the
[board instructions](../hw/bd/zcu216_dma_loopback/README.md#capture-to-host-latency).
