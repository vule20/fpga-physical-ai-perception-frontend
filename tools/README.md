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
