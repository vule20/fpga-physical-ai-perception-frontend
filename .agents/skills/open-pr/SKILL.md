---
name: open-pr
description: Branch, commit and open a pull request the way this repo requires (area prefixes, detailed commit messages, PR template with results tables). Use at the start of any task (to branch) and when a task is done or blocked (to open the PR).
---

# Branch, commit, open a PR

The full rules are in CONTRIBUTING.md. This is the checklist.

## Start of a task

1. Read the issue. For a milestone issue, post a short plan as a comment
   first: the PRs you will open, in order, and anything you need decided.
2. `git switch main && git pull`
3. `git switch -c <area>/<short-topic>` (areas: hls, rtl, bd, host, tools,
   models, docs, agents, ci). Never work on `main`.

## While working

- Commit each logical step separately:

  ```
  <area>: <what changed, imperative, <= 72 chars>

  Why: ...
  What: ...
  Verified: <numbers with source, tool version, part, clock>
  Notes: <workarounds, gaps, follow-ups>
  ```

- Formatting-only changes go in their own commit.
- If the change touches the packet format, a register map or the host API,
  update docs/design.md in the same commit.

## Before opening the PR

- The PR does one verifiable thing. If it grew, split it into several branches
  and PRs now.
- Rerun the checks you will report, from a clean build, and keep the commands.
- `git status` is clean of build outputs, datasets and absolute paths.

## Open the PR

1. Push: `git push -u origin <branch>`.
2. Title: `<area>: <outcome>`, e.g.
   `hls/resize: add 1280x720 -> 512x512 kernel, 1 LSB vs OpenCV`.
3. Body: fill `.github/pull_request_template.md` completely, starting with
   `Part of #N` (or `Closes #N` if this PR finishes the issue):
   - Summary with the headline number.
   - Changes, numbered.
   - Results tables grouped by level (csim, csynth, cosim, impl, hardware,
     end to end), before and after, every number with its source.
   - Correctness against the reference on real data.
   - Caveats, including noisy or negative results. Never drop them.
   - Interface impact checkbox.
   - Reproduce commands.
   - Commit list with one-line descriptions.
   - Footer naming the agent that wrote the description.
4. Open it with `gh pr create --base main --fill-first` and edit the body, or
   through the GitHub API if `gh pr create` is unavailable. Open it as a draft
   if the task is blocked, and say what blocks it in Caveats.
5. Request review from the owner. Do not merge your own PR.
