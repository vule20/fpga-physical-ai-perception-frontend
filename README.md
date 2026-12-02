# FPGA Physical-AI Perception Front-End

An open sensor-to-tensor front-end for physical AI. An FPGA sits next to the
sensors, turns raw radar and camera data into fused, time-stamped tokens, and
streams them over Ethernet to a heterogeneous host (CPU + GPU + NPU) that runs
the model.

- **Development board:** AMD ZCU216 (Zynq UltraScale+ RFSoC, XCZU49DR)
- **Low-cost port target:** AMD Kria KR260 (XCK26)
- **First host:** AMD Ryzen AI Max+ 395 (Zen 5 CPU, Radeon 8060S GPU, XDNA 2 NPU)

**Status:** design stage. No RTL/HLS yet. Phase 1 (camera path) is next.

## What it does

- **Radar chain:** range and Doppler FFTs, CFAR, angle estimation -> detections.
- **Camera chain:** resize, patchify, patch-change filter -> changed patches + mask.
- **Time base:** one 64-bit timestamp on every sample, frame and packet (PTP later).
- **Early fusion:** radar detections attached to the camera patches they land in.
- **Shaper:** UDP over 1/10/25GbE with per-stream priority and rate limits.
- **Control plane:** runtime registers over UDP, designed for per-frame updates.

First-pass estimates (before synthesis): ~14.5x data reduction for one radar
plus two 720p cameras, ~2.1 ms radar latency after the last chirp, ~320 DSP
slices in total. See [docs/design.md](docs/design.md), Section 7.

## Repository layout

```
AGENTS.md          instructions for AI coding agents (Claude Code reads it via CLAUDE.md)
CONTRIBUTING.md    workflow: issues, branches, commit messages, pull requests
.github/           PR and issue templates, CODEOWNERS, CI
.agents/skills/    shared agent skills in SKILL.md format (.claude/skills links here)
docs/
  design.md        architecture, block design, interfaces, estimates, risks
  build-plan.md    phases, gates, phase 1 detail, first coding-agent task
models/
  frontend_estimates.py   resource, latency and link estimates (Sections 7-8)
  breakeven_model.py      burst-aware FPGA vs host latency model per link speed
  partition_model.py      ZCU216 <-> Ryzen transfer costs for VLA-style tensors
  radar_cpu_bench.py      CPU baseline for a RADIal-size radar cube
  results/                JSON outputs of the scripts above
```

Planned later: `hw/` (HLS and RTL blocks, Vivado projects), `host/` (receiver
and host library), `tools/` (replay and test utilities).

## Working with AI agents

Agent instructions are in [AGENTS.md](AGENTS.md) and the workflow is in
[CONTRIBUTING.md](CONTRIBUTING.md). Project skills ship in `.agents/skills/`.

Optional, recommended for HLS and Vivado work: install AMD's
[ross-ai-assistant](https://github.com/Xilinx/ross-ai-assistant) skills on
your own machine, following its README. It needs either the Vivado AI
Extension (VS Code / Cursor) or the Vivado MCP Server, not both, and one
install method only (plugin, `npx skills add`, or copying), not several.
The repo works without it.

## Running the models

```
cd models
python3 frontend_estimates.py   # writes results/frontend_estimates.json
python3 breakeven_model.py      # reads results/cpu_bench.json
python3 partition_model.py
python3 radar_cpu_bench.py 40   # CPU baseline, 40 trials (needs numpy, scipy)
```

Every model input is tagged as verified spec (V), dataset parameter (D),
measured (M), literature (L) or assumption (A). Change the assumptions and rerun.

## License

Not chosen yet.
