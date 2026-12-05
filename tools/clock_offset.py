#!/usr/bin/env python3
"""Relate the board's PL counter to this host's clock, and report frame latency.

measure  ping the replay server's time block and log offset samples.
latency  combine those samples with a fe_receive.py log.

offset is the PL counter minus the host's time.time_ns(). Each ping assumes the
counter was read halfway through the round trip, so a sample is wrong by at most
half its round-trip time.
"""

import argparse
import csv
import json
import socket
import statistics
import sys
import time
from pathlib import Path

import replay_ctl
from replay_ctl import protocol
from replay_driver import TIME_HI, TIME_LO


def ping(sock, timeout=1.0):
    """Return (host time ns, offset ns, round trip ns) from one exchange."""
    start, start_mono = time.time_ns(), time.monotonic_ns()
    # One attempt: a resent request would make the round trip ambiguous.
    values = replay_ctl.transact(sock, protocol.READ, [(TIME_LO, 0), (TIME_HI, 0)],
                                 timeout=timeout, attempts=1, block_id=protocol.BLOCK_TIME)
    rtt = time.monotonic_ns() - start_mono
    middle = start + rtt // 2
    return middle, (values[TIME_LO] | values[TIME_HI] << 32) - middle, rtt


def fit(samples):
    """Least-squares line through (host ns, offset ns): origin, offset there, slope."""
    origin, first = samples[0][0], samples[0][1]
    x = [s[0] - origin for s in samples]
    y = [s[1] - first for s in samples]
    mean_x, mean_y = statistics.fmean(x), statistics.fmean(y)
    spread = sum((v - mean_x) ** 2 for v in x)
    slope = sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y)) / spread if spread else 0.0
    return origin, first + mean_y - slope * mean_x, slope


def spread_of(values):
    ordered = sorted(values)
    return {"min": ordered[0], "median": statistics.median(ordered),
            "p99": ordered[(99 * len(ordered) - 1) // 100], "max": ordered[-1]}


def summarize(best, rtts):
    origin, offset, slope = fit(best)
    residual = max(abs(o - offset - slope * (t - origin)) for t, o, _ in best)
    return {"samples": len(best), "pings": len(rtts),
            "span_s": (best[-1][0] - best[0][0]) / 1e9,
            "rtt_ms": spread_of([r / 1e6 for r in rtts]),
            "drift_ppm": slope * 1e6, "max_fit_residual_ms": residual / 1e6,
            "offset_bound_ms": max(r for _, _, r in best) / 2e6}


def measure(args):
    best, rtts, lost = [], [], 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            args.output.open("w", newline="", encoding="utf-8") as stream:
        sock.connect((args.host, args.port))
        writer = csv.writer(stream)
        writer.writerow(["host_ns", "offset_ns", "rtt_ns"])
        deadline = time.monotonic() + args.seconds
        while True:
            burst = []
            for _ in range(args.burst):
                try:
                    burst.append(ping(sock))
                except replay_ctl.ControlError as error:
                    if not str(error).startswith("no reply"):
                        raise
                    lost += 1
            if burst:
                rtts += [s[2] for s in burst]
                # The shortest round trip of a burst bounds the offset best.
                best.append(min(burst, key=lambda s: s[2]))
                writer.writerow(best[-1])
                stream.flush()
            if time.monotonic() >= deadline:
                break
            time.sleep(args.interval)
    if not best:
        raise replay_ctl.ControlError("no ping was answered")
    return {**summarize(best, rtts), "pings_lost": lost}


def latency(args):
    with args.offsets.open(newline="", encoding="utf-8") as stream:
        samples = [tuple(int(row[k]) for k in ("host_ns", "offset_ns", "rtt_ns"))
                   for row in csv.DictReader(stream)]
    with args.frames.open(newline="", encoding="utf-8") as stream:
        frames = [(int(r["t_capture"]), int(r["t_emit"]), int(r["t_receive"]))
                  for r in csv.DictReader(stream)]
    if not samples or not frames:
        raise ValueError("no offset samples or no frames")
    origin, offset, slope = fit(samples)
    capture_to_receive, capture_to_emit = [], []
    outside = 0
    for t_capture, t_emit, t_receive in frames:
        outside += not samples[0][0] <= t_receive <= samples[-1][0]
        host_capture = t_capture - offset - slope * (t_receive - origin)
        capture_to_receive.append((t_receive - host_capture) / 1e6)
        capture_to_emit.append((t_emit - t_capture) / 1e6)
    return {"frames": len(frames), "frames_outside_offset_samples": outside,
            "capture_to_receive_ms": spread_of(capture_to_receive),
            "capture_to_first_emit_ms": spread_of(capture_to_emit),
            "offset_bound_ms": max(r for _, _, r in samples) / 2e6,
            "drift_ppm": slope * 1e6}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    pinger = commands.add_parser("measure", help="log offset samples")
    pinger.add_argument("--host", required=True, help="board address")
    pinger.add_argument("--port", type=int, default=protocol.PORT)
    pinger.add_argument("--seconds", type=float, default=600)
    pinger.add_argument("--interval", type=float, default=1.0, help="between bursts, seconds")
    pinger.add_argument("--burst", type=int, default=8, help="pings per sample")
    pinger.add_argument("--output", type=Path, required=True, help="CSV of samples")
    report = commands.add_parser("latency", help="latency from a receiver log")
    report.add_argument("offsets", type=Path, help="CSV from measure, covering the run")
    report.add_argument("frames", type=Path, help="CSV from fe_receive.py --log")
    args = parser.parse_args(argv)
    if args.command == "measure" and (args.burst < 1 or args.seconds < 0 or args.interval < 0):
        parser.error("need at least one ping and non-negative times")
    try:
        result = measure(args) if args.command == "measure" else latency(args)
    except (replay_ctl.ControlError, OSError, ValueError, KeyError) as error:
        print(f"clock_offset: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
