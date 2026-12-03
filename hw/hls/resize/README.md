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
Vision 2025.2 branch, revision `b26c3c57586086f13cc17105b1a9d4eb54a66a41`.
The Tcl script targets `xczu49dr-ffvf1760-2-e` at 300 MHz.

From the repository root:

```sh
repo=$PWD
work=$(mktemp -d)
vision="$work/Vitis_Libraries"
git init -q "$vision"
git -C "$vision" sparse-checkout set vision/L1/include
git -C "$vision" fetch --depth=1 https://github.com/Xilinx/Vitis_Libraries.git \
  b26c3c57586086f13cc17105b1a9d4eb54a66a41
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

XSim 2025.2 RTL co-simulation on two DROID frames passed, with full byte-valid
masks, a single final `TLAST` per frame, a maximum absolute error of 1 LSB and
(with stalls) a mean of 0.239181 LSB.

| Co-simulation (2026-12-03) | Latency per frame, average |
| --- | ---: |
| No stalls | 1,168,362 cycles (3.89 ms at 300 MHz) |
| Randomized top-level stalls | 16,806,486 cycles |

The stalled run checks the stream protocol; its latency depends on the stall
pattern and is not a throughput figure.

Co-simulation without stalls was also run on all 20 DROID frames, as ten
two-frame runs because of simulator memory use. All ten passed, with a maximum
absolute error of 1 LSB, a mean of 0.268512 LSB and the same latency in each.

Vitis HLS 2025.2 C synthesis on `xczu49dr-ffvf1760-2-e` at the 300 MHz
target (2026-12-03):

| C synthesis estimate | Value |
| --- | ---: |
| Clock period | 2.498 ns |
| Frame latency | 945,050 cycles (3.150 ms at target clock) |
| Frame initiation interval | 945,048 cycles |
| Vitis Vision resize loop initiation interval | 1 cycle |
| LUT / FF / DSP | 4,291 / 4,039 / 16 |
| BRAM18K / URAM | 9 / 0 |

The no-stall co-simulation is about 24% slower than the synthesis estimate;
the cause has not been investigated.

The library revision matters: with the 2025.2 branch revision `e22b32c` the
resize loop had an initiation interval of 8 (24.585 ms per frame), caused by a
carried dependence in its flattened row and column loop.

Vivado implementation and board timing are measured when the kernel is
integrated with the replay design.
