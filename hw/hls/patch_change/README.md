# Camera patch-change filter

One call to `patch_change_top` consumes a 512×512 RGB8 frame from
[patchify](../patchify/README.md). The block compares each of its 1,024
patches with the last version it emitted, using the strict test
`sum(abs(current - reference)) > change_threshold * 768`.
The first frame after reset refreshes all patches. A positive refresh period
sends a full frame at that interval, counted from the last full refresh.
Zero disables periodic refresh. A period changed between invocations applies
to the elapsed frames since the last full refresh.

## Interface

| Port | Contract |
| --- | --- |
| `input` | 64-bit AXI4-Stream, 96 full beats per 16×16×3 patch in row-major order. The frame contains 98,304 beats. Dimensions are fixed, and input sidebands are assumed valid. |
| `decisions` | 8-bit AXI4-Stream, one byte (0 or 1) per input patch. TKEEP and TSTRB are 1. TLAST identifies decision 1,023. |
| `selected` | 64-bit AXI4-Stream, 96 full beats for each decision of 1. TLAST marks the end of each selected patch. A frame with no changes emits zero payload beats. |

The consumer can read the decision for a patch, then read its payload if
selected, before advancing to the next decision. It must drain selected data
during the frame. A consumer that waits for the complete decision stream
before reading any payload can stall the filter.

The standalone AXI4-Lite control bundle uses the following byte offsets.
Program settings between invocations. The suggested initial values come
from the [encoder study](../../../models/results/encoder_sensitivity.md).

| Offset | Register | Use |
| --- | --- | --- |
| `0x00` | HLS control | Start, done, idle, ready and auto-restart |
| `0x04`, `0x08`, `0x0c` | HLS interrupts | Global enable, interrupt enable and status |
| `0x10` | `change_threshold` | Integer mean difference in LSB, bits 7:0. Suggested value 4. |
| `0x18` | `full_refresh_period` | Unsigned frame interval, bits 31:0. Suggested value 30. |

The tolerance is zero decision mismatches and zero absolute error on
selected RGB bytes.

## Reproduce

From the repository root with Vitis HLS 2025.2, NumPy and OpenCV:

```sh
repo=$PWD
work=$(mktemp -d)
python3 tools/fetch_droid_clips.py
python3 hw/hls/patch_change/ref/prepare_reference.py "$work/reference" \
  --clip data/droid-clips/00_external.mp4 --clip data/droid-clips/00_wrist.mp4
python3 hw/hls/patch_change/ref/prepare_reference.py "$work/edge" \
  --clip data/droid-clips/00_external.mp4 --clip data/droid-clips/00_wrist.mp4 \
  --threshold 255 --refresh-period 0
mkdir "$work/main" "$work/edges"
(
  cd "$work/main"
  PATCH_CHANGE_REFERENCE="$work/reference" PATCH_CHANGE_FRAMES=32 PATCH_CHANGE_COSIM=1 \
    vitis-run --mode hls --tcl "$repo/hw/hls/patch_change/run_hls.tcl"
)
(
  cd "$work/edges"
  PATCH_CHANGE_REFERENCE="$work/edge" PATCH_CHANGE_FRAMES=32 PATCH_CHANGE_THRESHOLD=255 \
    PATCH_CHANGE_REFRESH=0 PATCH_CHANGE_CSIM_ONLY=1 \
    vitis-run --mode hls --tcl "$repo/hw/hls/patch_change/run_hls.tcl"
)
```

The main fixture contains 26 recorded frames, 13 from each DROID clip.
Four synthetic frames cover the first refresh, signed pixel differences,
the exact threshold, accumulation relative to the last sent patch, and
a frame with no selected patches. The final two frames repeat the last
recorded frame to test the frame-30 refresh and the empty frame after it.
The second C simulation uses the same sequence at the maximum threshold,
with periodic refresh disabled. Only the first frame should be sent.
The testbench compares every decision, payload byte and output framing
field against the generated fixture.

## Results

2026-12-08, Vitis HLS 2025.2 build 6295257, target
`xczu49dr-ffvf1760-2-e` at 300 MHz. Fixtures used Python 3.11.10,
NumPy 2.4.6 and OpenCV 4.11.0.

| Metric | Result | Source |
| --- | --- | --- |
| Threshold 4 and period 30 | 32 frames, 4,685 selected patches, zero decision mismatches and 0 LSB maximum and mean payload error | C simulation |
| Threshold 255 and period 0 | 32 frames, 1,024 selected patches, zero decision mismatches and 0 LSB maximum and mean payload error | C simulation |
| Random stalls on all three streams | Four synthetic frames with 1,029 selected patches, including an empty payload frame. Zero decision mismatches, 0 LSB maximum and mean payload error, and exact framing. | Vitis C/RTL co-simulation, XSim |
| Estimated clock period, 3.333 ns target | 2.328 ns | C synthesis |
| Frame latency at target clock | 108,546–209,922 cycles (0.362–0.700 ms) | C synthesis with no stream stalls |
| Frame initiation interval | 108,547–209,923 cycles, from no selected patches to all patches selected | C synthesis with no stream stalls |
| Read and send loop initiation interval | 1 cycle per 64-bit beat in each loop | C synthesis |
| Resources | 1,502 LUTs, 698 FFs, 2 BRAM18Ks, 0 DSPs, 24 URAMs | C synthesis |

The reference occupies 768 KiB per stream, mapped to 24 of the target's 80
URAMs. Vitis warned about URAM read-first limitations. The read and update
loops use separate phases and both achieved their requested initiation
interval. The current patch uses local BRAM so it can be written to the
reference and sent after the full-patch decision.
