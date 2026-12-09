# FPGA Physical-AI Perception Front-End

An open sensor-to-tensor front-end for physical AI. The goal is to process radar
and camera data on an FPGA near the sensors and stream fused, time-stamped
tokens over Ethernet to a host that runs the model.

- **Development board:** AMD ZCU216 (Zynq UltraScale+ RFSoC, XCZU49DR)
- **Low-cost port target:** AMD Kria KR260 (XCK26)
- **Development host:** a desktop running the receiver and reference code
- **Target host for model execution:** AMD Ryzen AI Max+ 395

**Status:** Phase 1 camera replay, resize and 30 fps streaming over wired
1GbE work on the ZCU216.

## What works today

| Area | Verified progress | Details |
| --- | --- | --- |
| DDR replay and resize | Board counters recorded 60 fps for about 10 minutes with zero replay errors on one resized stream. A separate DDR readback matched OpenCV within 1 LSB on all 20 DROID frames. | [ZCU216 board results](hw/bd/zcu216_dma_loopback/README.md#controlled-replay-with-the-faster-resize) |
| Frame timestamps | The controlled overlay latches a 64-bit PL counter on each frame's first accepted beat. Board tests verified one capture per frame and strictly increasing timestamps in resize and bypass modes. | [Board timestamp results](hw/bd/zcu216_dma_loopback/README.md#frame-timestamps) |
| Desktop UDP receiver | Paced loopback delivered 1,800 byte-identical frames at 30 fps with zero packet loss in each of three runs. | [Host loopback instructions and results](host/README.md) |
| Wired streaming | Resized frames reached the desktop over 1GbE at 30 fps for 10 minutes: 18,000 of 18,000, zero packet loss. A separate 600-frame run matched OpenCV within 1 LSB. | [Wired results](https://github.com/vule20/fpga-physical-ai-perception-frontend/pull/26) |
| Patch-change reference | A software study on recorded DROID clips measured payload reduction separately for external and wrist cameras. | [DROID study](models/results/patch_change.md) |

Board measurements used a ZCU216 Rev A with PYNQ 3.0.0 and Vivado 2025.2
overlays for XCZU49DR at 100 MHz DMA and 300 MHz resize. The host loopback ran
on a Core i7-14700 with Linux 6.8.0-151 and Python 3.11.10.

The shared wired LAN run measured 32.79 ms median and 48.14 ms p99
from PL capture to a complete frame on the desktop. The Phase 1 gate still
calls for an isolated-link measurement.
[Timestamp results](hw/bd/zcu216_dma_loopback/README.md#wired-pl-capture-timestamps-on-the-campus-lan) ·
[Ethernet milestone](https://github.com/vule20/fpga-physical-ai-perception-frontend/issues/10) ·
[Timestamp milestone](https://github.com/vule20/fpga-physical-ai-perception-frontend/issues/32)

## Try it

- Prepare a recorded RGB8 clip. [DROID replay fixture tool](tools/README.md)
- Check UDP reassembly and frame bytes on one machine. [Host loopback](host/README.md)
- Build the overlay and verify it on the board. [ZCU216 replay and resize](hw/bd/zcu216_dma_loopback/README.md)
- Run the offline regression suite from the repository root with `python3 -m unittest discover -s tests -v`.

## Planned architecture

- **Radar chain:** range and Doppler FFTs, CFAR, angle estimation -> detections.
- **Camera chain:** resize, patchify and patch-change filtering to send changed patches and a mask.
- **Time base:** one 64-bit timestamp on every sample, frame and packet (PTP later).
- **Early fusion:** radar detections attached to the camera patches they land in.
- **Shaper:** UDP over 1/10/25GbE with per-stream priority and rate limits.
- **Control plane:** runtime registers over UDP, designed for per-frame updates.

The full pipeline model estimates about 14.5× data reduction for one radar
and two 720p cameras, 2.1 ms radar latency after the last chirp, and 320 DSP
slices in total. The design spec records the assumptions, and the build plan
tracks the remaining gates. [Design estimates](docs/design.md#7-resource-throughput-and-latency-estimates) ·
[Build plan](docs/build-plan.md)

## Repository layout

```
AGENTS.md          instructions for AI coding agents (Claude Code reads it via CLAUDE.md)
CONTRIBUTING.md    workflow: issues, branches, commit messages, pull requests
.github/           PR and issue templates, CODEOWNERS, CI
.agents/skills/    shared agent skills in SKILL.md format (.claude/skills links here)
docs/
  design.md        architecture, block design, interfaces, estimates, risks
  build-plan.md    phase status, validation gates and bring-up plan
hw/
  hls/resize/      RGB8 resize kernel and OpenCV verification
  rtl/timestamp/   64-bit frame timestamp counter and testbench
  bd/             scripted ZCU216 overlays and board-side replay control
host/             UDP packet format, reassembly and receiver CLI
tools/            DROID fixtures, replay controls and UDP packet generator
tests/            offline host-side regression suite
models/
  frontend_estimates.py   resource, latency and link estimates (Sections 7-8)
  breakeven_model.py      burst-aware FPGA vs host latency model per link speed
  partition_model.py      ZCU216 <-> Ryzen transfer costs for VLA-style tensors
  radar_cpu_bench.py      CPU baseline for a RADIal-size radar cube
  patch_filter.py         software patch-change reference
  results/                model outputs and DROID patch-change report
```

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
