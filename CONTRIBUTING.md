# Contributing

This project is built mostly with AI coding agents (Claude Code, Codex, Cursor
and others) under human review. The rules below apply to everyone, human or
agent. Agents also read [AGENTS.md](AGENTS.md), which points back here.

## Workflow

1. **Start from an issue that states a goal.** Two templates:
   - [Milestone](.github/ISSUE_TEMPLATE/milestone.md): a goal, deliverables and
     acceptance criteria. It says what must be true and how it is measured, not
     how to build it. The agent decides the steps and may split the work into
     several PRs. Most work starts here.
   - [Task](.github/ISSUE_TEMPLATE/task.md): one small, specific problem
     (a bug, a follow-up, a single block).

   Issues do not repeat process rules; those live here and in AGENTS.md.
   For a milestone issue the agent first posts a short plan as a comment on the
   issue: the PRs it will open, in order, and anything it needs decided. The
   owner can correct the plan before code is written.
2. **Branch from `main`.** Never commit to `main` directly.
   Branch name: `<area>/<short-topic>`, for example `hls/resize`,
   `host/udp-receiver`, `docs/wire-format`, `models/link-sweep`.
3. **Small commits** with messages that follow the rules below.
4. **Always open a pull request**, written with the
   [PR template](.github/pull_request_template.md). An agent opens the PR when
   its piece is done, or as a draft if it is blocked. A PR that finishes part
   of a milestone says `Part of #N`; the PR that completes the last deliverable
   says `Closes #N`. Tick the deliverables on the issue as they land.
   If an acceptance criterion cannot be met, say so on the issue with the
   measured number. Do not lower the bar quietly.
5. **Review, then merge.** The owner reviews every PR. Changes to
   `AGENTS.md`, `CONTRIBUTING.md`, `.agents/`, `.claude/` and `.github/` always
   need the owner's review (see CODEOWNERS), because agents follow those files.
6. **Squash or rebase merge** to keep `main` linear. Delete the branch after.

### Keep PRs small

One PR does one thing that can be verified on its own: one kernel, one host
component, one doc section, one model change. If a PR grows past one
reviewable change (rough guide: one block, or about 500 lines of non-generated
code), split it before asking for review. Large stacked PRs get split anyway,
which costs more than splitting early. A milestone issue is allowed to be big;
its PRs are not.

## Areas

| Area | Path | Commit / branch prefix |
| --- | --- | --- |
| HLS kernels | `hw/hls/<block>/` | `hls/<block>` |
| RTL blocks | `hw/rtl/<block>/` | `rtl/<block>` |
| Block design | `hw/bd/` | `bd` |
| Host library and receiver | `host/` | `host` |
| Tools, replay, tests | `tools/` | `tools` |
| Models and baselines | `models/` | `models` |
| Design spec and plans | `docs/` | `docs` |
| Agent setup | `AGENTS.md`, `.agents/`, `.claude/` | `agents` |
| CI and repo settings | `.github/` | `ci` |

## Commit messages

```
<area>: <what changed, imperative, max 72 characters>

Why: the problem or goal, in one or two sentences.

What: the change, a few lines or bullets. Name files or blocks when it helps.

Verified: how, with numbers and their source, e.g.
  csim, 20 RADIal frames: max abs error 1 LSB, mean 0.21
  csynth, Vitis HLS <version>, XCZU49DR-2 @ 300 MHz: II=1, 41 DSP, 12 BRAM

Notes: workarounds, known gaps, follow-ups (omit if none).

<trailers>
```

Rules:

- Subject: `<area>:` prefix from the table, imperative mood ("Add", "Fix",
  "Cut"), no trailing period. Say the effect when you can ("cut resize latency
  from 3.1 to 2.4 ms") rather than only the action.
- Body: wrap at 72 columns. Explain why, not only what.
- Every number names its source: model estimate, csim, csynth, cosim,
  implementation report, or hardware. Include tool version, part and clock for
  hardware numbers. Never present an estimate as a measurement.
- Negative or noisy results are reported, not dropped.
- One logical change per commit. Formatting-only changes go in their own commit.
- Agents add their tool's co-author or attribution trailer when their tool
  provides one.

## Pull requests

Use the [PR template](.github/pull_request_template.md). In short:

- **Title:** `<area>: <outcome>`, the same style as a commit subject.
- **Summary first:** what the PR does and the headline result, in a few lines.
- **Changes:** numbered, one line each, independent where possible.
- **Results:** tables, grouped by measurement level (kernel csim, csynth,
  cosim, on hardware, end to end), with before and after where there is a
  before. Every number with its source, tool version, part and clock.
- **Correctness:** checked against the reference on real recorded data; state
  the dataset, the number of frames or cubes, and the error metric.
- **Caveats:** noisy, partial or negative results, and anything not done.
- **Interface impact:** whether docs/design.md changed (packet format,
  registers, APIs).
- **Commits:** list with one-line descriptions.
- If an agent wrote the description, say so in the footer.

## Testing

Add host-side regression tests under `tests/` when a change adds or modifies
host-side behavior. Run `python3 -m unittest discover -s tests -v` from the
repository root and record the result in the PR. Generate small fixtures at
test time and keep the suite runnable without a network or FPGA board. Keep
HLS and RTL testbenches with the block they exercise. Report real-data and
hardware results with the reproduction commands in the PR.

## Repository hygiene

- Never commit build outputs, bitstreams (unless a release asks for one),
  datasets, secrets, license files or machine-specific paths.
- Projects rebuild from Tcl and scripts in the repo.
- Python scripts run from any directory.
