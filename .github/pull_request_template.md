<!--
Title: <area>: <outcome>   e.g. "hls/resize: add Vitis Vision 1280x720 -> 512x512 kernel, 1 LSB vs OpenCV"
Keep the PR to one verifiable change. Delete sections that do not apply; keep the headings that do.
-->

Branch: `<branch>` · Base: `main` @ `<short sha>` · Issue: `Part of #N` or `Closes #N`

## Summary

<!-- 2-4 lines: what this PR does and the headline result with its number. -->

## Changes

1. <!-- one line per change, independent where possible -->
2.

## Results

<!-- Group by measurement level. Every number states its source. Before/after when there is a before. -->

**Environment:** tool <name + version> · part <e.g. XCZU49DR-2> · clock <MHz> · host <machine, OS>

| Metric | Before | After | Source |
| --- | --- | --- | --- |
| | | | csim / csynth / cosim / impl / hardware / model |

## Correctness

<!-- Dataset, number of frames or cubes, reference used, error metric and tolerance, result. -->

| Check | Data | Metric | Result | Tolerance |
| --- | --- | --- | --- | --- |
| | | | | |

## Caveats

<!-- Noisy, partial or negative results; what is not done; known gaps. Write "None" if none. -->

## Interface impact

- [ ] No change to the packet format, register maps or host API
- [ ] Changed, and docs/design.md is updated in this PR

## How to reproduce

```
# commands to rebuild and rerun the checks above
```

## Commits

- `<sha>` <!-- one-line description -->

<!-- If an AI agent wrote this description, say which one here. -->
