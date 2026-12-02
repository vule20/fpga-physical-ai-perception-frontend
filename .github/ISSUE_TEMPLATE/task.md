---
name: Task
about: One small, specific problem. For a larger goal use the Milestone template.
title: "<area>: <one specific problem>"
labels: task
---

## Problem

<!-- One specific problem, in a few sentences. If it needs "and also", split it into two issues. -->

## Context

<!-- Links: docs/design.md section, build-plan phase, related issues or PRs, data to use. -->

## Done when

- [ ] <!-- measurable outcome, e.g. "csim max abs error <= 1 LSB on 20 RADIal frames" -->
- [ ] Results reported with their source (model, csim, csynth, cosim, impl, hardware), tool version, part and clock
- [ ] PR opened with the PR template; commits follow CONTRIBUTING.md

## Guardrails

- Work on a branch `<area>/<short-topic>`; never push to `main`.
- If a tool, library version or build step fails, try a workaround inside the
  repo (another version, an adjusted flow) and record what changed and why.
- Do not commit build outputs, datasets or machine-specific paths.
- Do not change files outside this task's area without saying why in the PR.
