#!/usr/bin/env python3
"""Draw the patch-change figure from the sweep results. Needs Matplotlib."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


RESULTS = Path(__file__).resolve().parent / "results"
SERIES = (("external", "External camera", "#2a78d6", "o"),
          ("wrist", "Wrist camera", "#eb6834", "s"))
PANELS = (
    ("Patches sent per frame, mean", "%",
     lambda s: 100 * s["changed_fraction"]["mean"]),
    ("Data reduction against raw 512x512", "x",
     lambda s: s["reduction"]),
)


def main():
    data = json.loads((RESULTS / "patch_change.json").read_text(encoding="utf-8"))
    chosen = [s for s in data["settings"] if s["patch"] == 16 and s["refresh_period"] == 0]
    thresholds = [s["threshold"] for s in chosen]
    figure, axes = plt.subplots(1, 2, figsize=(9, 3.8), facecolor="white")
    for axis, (title, unit, value) in zip(axes, PANELS):
        for role, label, color, marker in SERIES:
            values = [value(s[role]) for s in chosen]
            axis.plot(thresholds, values, color=color, marker=marker, linewidth=2,
                      markersize=6, label=label)
            axis.annotate(f"{values[-1]:.0f}{unit}", (thresholds[-1], values[-1]),
                          xytext=(7, 0), textcoords="offset points", va="center", fontsize=8)
        axis.set_title(title, fontsize=10, loc="left")
        axis.set_xscale("log", base=2)
        axis.set_xticks(thresholds, [str(t) for t in thresholds])
        axis.set_xlabel("Threshold (mean absolute difference, 0-255)", fontsize=9)
        axis.set_ylim(bottom=0)
        axis.grid(axis="y", color="#dddddd", linewidth=0.6)
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(labelsize=8)
    axes[0].legend(frameon=False, fontsize=9)
    figure.suptitle("DROID, 15 episodes, 16x16 patches, no periodic refresh (host model)",
                    fontsize=9, x=0.01, ha="left")
    figure.tight_layout()
    figure.savefig(RESULTS / "patch_change.png", dpi=160)


if __name__ == "__main__":
    main()
