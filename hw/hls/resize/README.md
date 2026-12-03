# RGB8 bilinear resize

`resize_top` processes one 1280×720 RGB8 frame into one 512×512 RGB8 frame.
The input and output are 64-bit AXI streams. Byte lane zero is the first
byte in the stream. Pixels are packed as consecutive R, G, B bytes in
row-major order and can span beats. Every beat has all eight byte lanes
valid. The producer supplies one complete input frame per invocation and
asserts `TLAST` on its final beat. The kernel consumes the fixed input
length and asserts output `TLAST` on the final output beat.

The kernel uses the standard HLS `ap_ctrl_hs` AXI-Lite interface. The frame
dimensions are fixed at synthesis. The board integration defines the camera
replay register map separately.

| Offset | Generated register |
| --- | --- |
| `0x00` | Control and status. Start is bit 0, done is bit 1, idle is bit 2, ready is bit 3, auto-restart is bit 7, and interrupt is bit 9. |
| `0x04` | Global interrupt enable |
| `0x08` | Interrupt enables for done and ready |
| `0x0c` | Interrupt status for done and ready |

## Run the checks

Use Vitis HLS 2025.2, Vivado/XSim 2025.2 for RTL co-simulation, and Python
with NumPy and OpenCV. The kernel uses `xf::cv::resize` from the AMD Vitis
Vision 2025.2 branch, revision `e22b32c885e1803fc0ada751e912b02cfcd24f87`.
The Tcl script targets `xczu49dr-ffvf1760-2-e` at 300 MHz.

From the repository root:

```sh
repo=$PWD
work=$(mktemp -d)
vision="$work/Vitis_Libraries"
git init -q "$vision"
git -C "$vision" sparse-checkout set vision/L1/include
git -C "$vision" fetch --depth=1 https://github.com/Xilinx/Vitis_Libraries.git \
  e22b32c885e1803fc0ada751e912b02cfcd24f87
git -C "$vision" checkout --detach FETCH_HEAD

python3 tools/prepare_droid_replay.py --output-dir "$work/fixture"
python3 hw/hls/resize/ref/prepare_reference.py "$work/fixture" "$work/reference"

cd "$work"
VITIS_VISION_INCLUDE="$vision/vision/L1/include" RESIZE_REFERENCE="$work/reference" \
  RESIZE_COSIM=1 vitis-run --mode hls --tcl "$repo/hw/hls/resize/run_hls.tcl"
```

The C testbench compares every RGB channel sample against OpenCV
`INTER_LINEAR` and fails if any absolute error exceeds 1 LSB. It also checks
the output length, byte-valid masks, and final `TLAST` across successive
frames. C simulation defaults to 20 real DROID frames. With
`RESIZE_COSIM=1`, the RTL check uses the first two frames and inserts random
stalls on the top-level interfaces.

On the verification host, XSim stayed open after reporting `2 / 2` completed
transactions. Once the `sim/tv/rtldatafile` output files contain their final
`[[[/runtime]]]` markers, run the generated Vitis verifier directly from a
separate terminal:

```sh
cd "$work/resize_hls/solution/sim/wrapc_pc"
./cosim.pc.exe "$work/reference/input.rgb" "$work/reference/expected.rgb" 2
```

The verifier reuses the same C++ assertions and returns a nonzero exit code
on an output or framing failure. Stop the original XSim run after verifying
that both transactions completed and the post-check passed.

## Results

Vitis HLS 2025.2 C simulation against OpenCV 4.11.0 gave a maximum absolute
error of 1 LSB and a mean of 0.268512 LSB across 20 DROID frames. No channel
sample exceeded the 1 LSB tolerance.

XSim 2025.2 RTL co-simulation with randomized stalls produced 98,304 AXI
beats per frame on two DROID frames. Each frame had full byte-valid masks
and a single final `TLAST`. Against OpenCV, the maximum absolute error was
1 LSB and the mean was 0.239181 LSB. The two transactions took 19,302,694
and 19,341,674 simulated cycles with stalls enabled.

Vitis HLS 2025.2 C synthesis on `xczu49dr-ffvf1760-2-e` at the 300 MHz
target (2026-12-03):

| C synthesis estimate | Value |
| --- | ---: |
| Clock period | 2.412 ns |
| Frame latency | 7,375,384 cycles (24.585 ms at target clock) |
| Frame initiation interval | 7,375,381 cycles |
| Vitis Vision resize loop initiation interval | 8 cycles |
| LUT / FF / DSP | 4,058 / 3,182 / 16 |
| BRAM18K / URAM | 9 / 0 |

Vivado implementation and board timing are measured when the kernel is
integrated with the replay design.
