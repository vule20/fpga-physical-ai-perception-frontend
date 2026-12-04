# Frame timestamp

`frame_timestamp` holds the 64-bit time counter of
[design.md section 5.3](../../../docs/design.md#53-time-base) and latches it when
a frame enters. The AXI4-Stream passes through combinationally. One clock
(`aclk`) serves the stream and AXI-Lite; `aresetn` is synchronous, active low.

- The counter starts at 0 on reset and adds `NS_PER_CYCLE` (default 10, for a
  nominal 100 MHz) every cycle. It is nanoseconds at the nominal clock; the
  real clock's error has to be measured against the host.
- The capture is the counter value in the cycle that accepts the first beat
  (`TVALID` and `TREADY`), so a stalled frame is stamped when it is accepted.
- Only the latest capture is kept. Read it before the next frame starts;
  `frame_count` shows whether another frame arrived.

Registers are in
[design.md](../../../docs/design.md#frame-timestamp-registers).

## Checks

From a scratch directory, with Vivado 2025.2 (`repo` is the repository root):

```sh
sh "$repo/hw/rtl/timestamp/run_sim.sh"
vivado -mode batch -source "$repo/hw/rtl/timestamp/synth.tcl"
```

The testbench compares captures with its own cycle count over single-beat,
back-to-back and randomly stalled frames, reads the 64-bit values across a
carry, and checks reset, ignored writes and stream pass-through.

## Results

| Metric | Value | Source |
| --- | --- | --- |
| Testbench | 1,844 checks, 243 beats, 0 errors | XSim 2025.2 |
| CLB LUTs / registers | 110 / 257 | out-of-context synthesis, Vivado 2025.2 |
| BRAM / DSP | 0 / 0 | same |
| Setup / hold slack at 100 MHz | +9.154 / +0.069 ns | same, not placed or routed |

Part `xczu49dr-ffvf1760-2-e`, 2026-12-04. These figures are for the block alone; the
[board README](../../bd/zcu216_dma_loopback/README.md#frame-timestamps) has the
overlay and hardware results.
