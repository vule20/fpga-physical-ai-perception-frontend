---
name: hls-kernel
description: Build, verify and report a Vitis HLS kernel in this repo (C simulation against a Python/OpenCV reference, then C synthesis reports). Use when creating or changing anything under hw/hls/.
---

# HLS kernel workflow

Draft v0. Refine it after the first kernel (phase 1 resize) has gone through
the full flow on real tools.

## Folder

Each kernel lives in `hw/hls/<block>/`:

```
src/          kernel source (.cpp/.h), top function named <block>_top
tb/           C simulation testbench
ref/          Python reference (NumPy / OpenCV) that writes expected outputs
run_hls.tcl   creates the project, runs csim, csynth, optionally cosim
README.md     interface, parameters, tolerance, latest results with sources
```

## Tool steps vs project rules

This skill holds the project's rules. For the tool mechanics, use AMD's ROSS
skills if they are installed (`hls-architect` to plan, `hls-run-flow` to run
csim/csynth/cosim, `hls-optimize` for II, latency and resources); otherwise
drive Vitis HLS from `run_hls.tcl` directly. Either way, every step below
still applies, and this skill wins where the two differ.

## Steps

1. **Interface first.** AXI-Stream for data, AXI-Lite (`s_axilite`) for
   control registers, matching docs/design.md. Write the register list in the
   README before writing the kernel.
2. **Reference.** Write `ref/` in Python. It reads the same input frames or
   cubes as the testbench and writes expected outputs to a temp folder outside
   the repo (never commit data).
3. **C simulation.** The testbench runs the kernel on real recorded data and
   compares with the reference. Report max and mean absolute error, and fail if
   the error exceeds the tolerance stated in the README.
4. **C synthesis** for the target part and clock (default: XCZU49DR-2, 300 MHz).
   Record latency, initiation interval, LUT, FF, DSP, BRAM and URAM.
5. **Co-simulation** when the kernel's timing or stream protocol matters to its
   neighbours (always before it goes into the block design).
6. **Update the README** with a results table: metric, value, source (csim,
   csynth, cosim), tool version, part, clock, date.
7. **Commit** with a detailed message: what was built, verification numbers and
   their source, any workaround.

## Rules

- Reuse Vitis libraries where one fits; note the library version used.
- No absolute paths in Tcl or sources; take the part, clock and library path
  from variables or the environment.
- If a tool step fails, try a workaround inside the repo and record it; do not
  silently skip a step.
- Estimates from docs/design.md are not results. Replace them only with
  numbers from this flow, labeled with their source.
