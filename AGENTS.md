# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor and others)
working in this repository. Humans: see [README.md](README.md).

## Project

An open sensor-to-tensor front-end for physical AI. The FPGA (AMD ZCU216,
XCZU49DR; later Kria KR260, XCK26) turns raw radar and camera data into fused,
time-stamped tokens and streams them over UDP to a host (AMD Ryzen AI Max+ 395)
that runs the model.

- Design spec: [docs/design.md](docs/design.md). The source of truth for
  interfaces, packet format and register maps.
- Build plan and current phase: [docs/build-plan.md](docs/build-plan.md).
- Estimates and baselines: [models/](models/).

## Layout

```
docs/      design spec and build plan
models/    Python estimate models and CPU baselines; results/ holds their JSON
hw/        HLS and RTL blocks, Vivado projects (planned)
  hls/<block>/   one folder per HLS kernel: src/, tb/, ref/, run_hls.tcl, README.md
  rtl/<block>/   small RTL blocks with their own testbenches
  bd/            Vivado block design, rebuilt from Tcl
host/      host receiver and host library, C with Python bindings (planned)
tools/     replay, packet and test utilities
tests/     automated host-side regression tests
.agents/skills/  shared agent skills (SKILL.md format); .claude/skills links here
```

Create the planned folders when the first file for them lands, following this
layout.

## Implementation rules

- **HLS by default.** Streaming kernels are Vitis HLS C++ with AXI-Stream data
  and AXI-Lite control. Reuse AMD libraries first (Vitis Vision for resize and
  demosaic; Vivado FFT IP or Vitis DSP SSR FFT for FFTs, after checking the
  library is still maintained in the installed version).
- **RTL only where cycle-exact behavior matters:** the timestamp counter, PTP
  hooks, and glue to the Ethernet MAC. Keep RTL blocks small and testbenched.
- **Ethernet:** AMD 10G/25G Ethernet IP or verilog-ethernet (MIT). Do not pull
  in code under copyleft hardware licenses (e.g. CERN-OHL-S) without the
  owner's approval.
- **Everything rebuilds from scripts.** Vivado and Vitis HLS projects are
  created from Tcl in the repo. No state that only exists in a GUI project.
- **Every kernel has a reference.** A C simulation testbench compares against a
  Python/NumPy/OpenCV reference on real recorded data. State the error metric
  and the tolerance in the kernel's README.
- **Interfaces follow docs/design.md.** If a change alters the packet header,
  payload layout or a register map, update docs/design.md in the same commit.

## Tests

- Put host-side automated regression tests under `tests/`. Name Python
  tests `test_*.py` and run `python3 -m unittest discover -s tests -v`
  from the repository root before opening the PR.
- Add or update tests for changes to host-side behavior. For a bug fix,
  include a case that reproduces the failure before the fix when practical.
  Prefer exercising the public entry point and checking observable output.
- Keep the host suite runnable without network access, recorded datasets,
  vendor FPGA tools, or a board. Generate small fixtures under temporary
  directories. Document any tool dependencies and make them available in CI.
- Keep HLS and RTL testbenches alongside their blocks. Document real-data
  and hardware validation in the relevant component README and PR.

## Reporting numbers

Every reported number says where it came from: model estimate, C simulation,
C synthesis, co-simulation, post-implementation report, or measured on
hardware. Include the tool version, target part and clock. Never present an
estimate as a measurement.

## Never commit

- Build outputs (Vivado/HLS project folders, .runs, .gen, logs, bitstreams
  unless a release asks for one). See .gitignore.
- Datasets or excerpts of them. Fetch scripts are fine; check the dataset
  license before adding one.
- Secrets, license files, machine-specific absolute paths.

## Git workflow (full rules in CONTRIBUTING.md)

- Never commit to `main`. Start every task on a branch `<area>/<short-topic>`
  (areas: hls, rtl, bd, host, tools, models, docs, agents, ci).
- Commit messages: `<area>: <imperative summary, <= 72 chars>`, then a body
  with Why, What, Verified (numbers with their source) and Notes. One logical
  change per commit.
- Always finish a task by opening a pull request with
  `.github/pull_request_template.md` filled in: summary with the headline
  number, numbered changes, results tables by measurement level with before
  and after, correctness on real data, caveats including negative results,
  interface impact, reproduce commands, commit list. Open it as a draft if
  blocked. Never merge your own PR.
- Keep each PR to one verifiable change. Split before review, not after.
- Use the `open-pr` skill for the checklist.

## Working style

- Work comes from an issue. A milestone issue states a goal, deliverables and
  acceptance criteria; you choose the steps. Post a short plan as a comment on
  the issue first (the PRs you will open, in order, and anything you need
  decided), then work through it one small PR at a time. Use `Part of #N` in
  PRs and `Closes #N` in the last one.
- Each PR does one verifiable thing, even when the issue is large. If the work
  grows beyond the issue, stop and say what else is needed.
- If an acceptance criterion cannot be met, report the measured number on the
  issue. Do not lower the criterion or drop the result.
- When a tool, library version or build step fails, try a workaround yourself
  (another version, an adjusted flow, a documented flag) before giving up, and
  record what you changed and why in the README or commit message. Stay inside
  the repository; do not change system-wide settings without saying so.
- Keep Python scripts runnable from any directory (paths relative to the script).

## Skills

Reusable workflows live in `.agents/skills/<name>/SKILL.md` (Agent Skills
format). Read the matching skill before starting that kind of task:

- `hls-kernel`: build, test and report an HLS kernel.
- `open-pr`: branch, commit and open a pull request the way this repo requires.

### Optional: AMD ROSS skills for tool steps

AMD's [ross-ai-assistant](https://github.com/Xilinx/ross-ai-assistant) (MIT)
provides skills for the AMD tools themselves. They are not vendored here; a
contributor installs them on their own machine (see README). If they are
available in your session, use them for the tool mechanics and keep this
repo's skills for the project rules:

| Step | ROSS skill to use if installed |
| --- | --- |
| Plan an HLS kernel's architecture | `hls-architect` |
| Run C simulation / synthesis / co-simulation | `hls-run-flow` |
| Improve II, latency or resources | `hls-optimize` |
| Simulate or lint RTL | `vivado-simulate-rtl`, `vivado-rtl-lint` |
| Timing checks after implementation | `vivado-timing-methodology-checks` |
| Configure Vivado IP | `vivado-ip-configurator` |
| On-board debug | `hw-ila-debug`, `hw-vio-debug` |

Rules when combining them:

- This repo's rules win where they differ: folder layout, the reference check
  on real data, the results table with sources, interfaces matching
  docs/design.md, and the git workflow.
- Do not let a ROSS skill write outside the task's folder or change repository
  structure without saying so in the PR.
- If ROSS skills are not installed, do the same steps by hand with the Vitis
  HLS and Vivado command-line tools. Nothing in this repo requires them.
- ROSS does not list skills for RFSoC data converters or the Vitis Vision/DSP
  libraries; use AMD's documentation for those.
