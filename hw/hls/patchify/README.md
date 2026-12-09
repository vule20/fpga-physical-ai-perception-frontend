# RGB8 patchify

`patchify_top` reorders one 512×512 RGB8 frame into 1,024 contiguous 16×16
patches. Patch indices run left to right, then top to bottom. Within a patch,
pixels follow the same row-major order and the channel order is R, G, B.
The sequence matches [the Python reference](../../../models/patch_filter.py).

## Interface

| Port | Contract |
| --- | --- |
| Input AXI4-Stream | 64-bit packed raster RGB8, byte 0 in bits 7:0. A fixed 98,304 full beats per frame, matching the resize output. |
| Output AXI4-Stream | 64-bit packed patch data with the same byte order. Each patch occupies 96 beats. TKEEP and TSTRB mark all eight bytes valid. TLAST marks the final beat of the frame. |
| AXI4-Lite control | Standard HLS control bundle at offset `0x00` (start, done, idle, ready, auto-restart), with the standard interrupt registers at `0x04`, `0x08` and `0x0c`. |

Dimensions are fixed at synthesis. The kernel takes frame boundaries from the
fixed input length. It assumes valid full input beats and does not inspect
input TLAST, TKEEP or TSTRB. One 16-row buffer holds 24 KiB of input.
The block alternates between filling that buffer in raster order and
draining it in patch order, so upstream sees backpressure during the drain.

The correctness tolerance is zero absolute error per RGB byte. The stream
test also checks the output beat count, byte-valid masks and frame TLAST.

## Reproduce

From the repository root with Vitis HLS 2025.2, NumPy, OpenCV and Icarus
Verilog available:

```sh
repo=$PWD
work=$(mktemp -d)
python3 tools/fetch_droid_clips.py
python3 hw/hls/patchify/ref/prepare_reference.py "$work/reference" \
  --clip data/droid-clips/00_external.mp4 --clip data/droid-clips/00_wrist.mp4
(
  cd "$work"
  PATCHIFY_REFERENCE="$work/reference" PATCHIFY_FRAMES=21 \
    vitis-run --mode hls --tcl "$repo/hw/hls/patchify/run_hls.tcl"
)
iverilog -g2012 -s patchify_rtl_tb -o "$work/patchify_rtl.vvp" \
  hw/hls/patchify/tb/patchify_rtl_tb.sv "$work"/patchify_hls/solution/syn/verilog/*.v
vvp "$work/patchify_rtl.vvp" \
  "+input=$work/reference/input.rgb" "+expected=$work/reference/expected.rgb"
```

C simulation checks a seeded synthetic frame and the first ten frames of each
of two pinned DROID clips. OpenCV resizes the recorded frames with
`INTER_LINEAR` and converts them to RGB8. The reference uses
`PatchFilter.split()` to produce the byte order expected from the kernel.
The Icarus test streams the synthetic frame and the first external camera
frame through the generated RTL with auto-restart, periodic input gaps
and output backpressure. It also checks that output data and sidebands
stay stable while stalled. For a synthetic-only C simulation, omit both
`--clip` flags, set `PATCHIFY_FRAMES=1` and skip the two-frame Icarus test.

Set `PATCHIFY_COSIM=1` to also run the Vitis C/RTL co-simulation with
random four-cycle stalls on both data streams. The checked-in stall profile
keeps the full-frame simulation practical. The default Vitis random-stall
run was stopped after making slow progress with delays of up to 256 cycles.
[AMD co-simulation options](https://docs.amd.com/r/2025.2-English/ug1399-vitis-hls/cosim_design)

## Results

2026-12-08, Vitis HLS 2025.2 build 6295257, target
`xczu49dr-ffvf1760-2-e` at 300 MHz. The reference used Python 3.11.10,
NumPy 2.4.6 and OpenCV 4.11.0.

| Metric | Result | Source |
| --- | --- | --- |
| Correctness on 1 synthetic and 20 recorded frames | 0 LSB maximum and mean absolute error. Output framing passed. | C simulation |
| Estimated clock period, 3.333 ns target | 2.346 ns | C synthesis |
| Frame latency with no interface stalls | 196,930 cycles (0.656 ms at 300 MHz) | C synthesis |
| Frame initiation interval with no interface stalls | 196,931 cycles (about 1,523 frames/s at 300 MHz) | C synthesis |
| Initiation interval within the fill and drain loops | 1 cycle per 64-bit beat in each loop | C synthesis |
| Resources | 649 LUTs, 225 FFs, 14 BRAM18Ks, 0 DSPs, 0 URAMs | C synthesis |
| Two frames with randomized stream stalls | 0 LSB maximum and mean absolute error. Output framing passed. | Vitis C/RTL co-simulation, XSim |
| Two consecutive frames with stalls | Exact data, byte-valid masks and TLAST. Output stable through 57,317 cycles of asserted TVALID with TREADY low. | Synthesized RTL, Icarus Verilog 13.0 development build |
