#!/usr/bin/env python3
"""Summarize completed focused controls without pooling the two passes."""
import argparse
import csv
from collections import defaultdict
from math import isfinite
from pathlib import Path
from statistics import median


def read_log(path, mechanism=False, network=False):
    samples = defaultdict(list)
    control = None
    verified = False
    finished = set()
    lines = path.read_text().splitlines()
    if lines.count("CLIFFS_DONE") != 1:
        raise ValueError(f"{path}: diagnostic job is incomplete")
    for line in lines:
        if line.startswith("CONTROL,"):
            if control is not None:
                raise ValueError("Overlapping controls")
            _, pass_id, config, mode = line.split(",")
            control = (int(pass_id), config, mode)
            if control in finished:
                raise ValueError("Duplicate control")
            verified = False
        elif line.startswith("CLIFF,"):
            _, mode, size, batch, lanes, order, method, seconds = line.split(",")
            if control is None or mode != control[2]:
                raise ValueError("Timing outside its control")
            seconds = float(seconds)
            if not isfinite(seconds) or seconds <= 0 or int(batch) not in range(3):
                raise ValueError("Invalid sample")
            key = (*control, int(size), int(lanes), int(order), method)
            if any(b == int(batch) for b, _ in samples[key]):
                raise ValueError("Duplicate batch")
            samples[key].append((int(batch), seconds * 1e6))
        elif line.startswith("CLIFF_VERIFIED,"):
            if control is None or line.split(",")[1] != control[2]:
                raise ValueError("Unexpected verification marker")
            verified = True
        elif line.startswith("CONTROL_DONE,"):
            _, pass_id, config, mode = line.split(",")
            if control != (int(pass_id), config, mode) or not verified:
                raise ValueError("Unverified control")
            finished.add(control)
            control = None
    expected = {(p, c, m) for p in (1, 2)
                for c in ("default", "rd64", "rd128", "eager128", "neighbor64", "socket1m")
                for m in (("collective",) if c in ("default", "neighbor64")
                          else ("collective", "exchange"))}
    if mechanism:
        expected = {(p, c, "exchange") for p in (1, 2)
                    for c in ("rd64", "rndv0", "sendonly", "noput")}
    if network:
        expected = {(p, c, m) for p in (1, 2) for c in ("auto", "ib0")
                    for m in ("collective", "exchange")}
    if control is not None or finished != expected:
        raise ValueError("Missing completed controls")
    for c in expected:
        groups = {k: v for k, v in samples.items() if k[:3] == c}
        if len(groups) != (21 * 5 if c[2] == "collective" else 15 * 4):
            raise ValueError(f"Missing sizes or methods: {c}")
        if any(len(v) != 3 for v in groups.values()):
            raise ValueError(f"Missing batches: {c}")
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "figures-cliffs")
    parser.add_argument("--mechanism", action="store_true", help="Analyze cliffs_mechanism.pbs")
    parser.add_argument("--network", action="store_true", help="Analyze network_cliffs.pbs")
    args = parser.parse_args()
    samples = read_log(args.log, args.mechanism, args.network)
    args.output.mkdir(parents=True, exist_ok=True)
    header = ["pass", "config", "mode", "bytes", "lanes", "receive_first", "method"]
    with (args.output / "samples.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header + ["batch", "time_us"])
        for key, values in sorted(samples.items()):
            for batch, value in sorted(values):
                writer.writerow((*key, batch, value))
    with (args.output / "summary.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header + ["median_us", "min_us", "max_us"])
        for key, values in sorted(samples.items()):
            times = [v for _, v in values]
            writer.writerow((*key, median(times), min(times), max(times)))
    with (args.output / "adjacent_ratios.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["pass", "config", "mode", "lanes", "receive_first", "method",
                         "before_bytes", "after_bytes", "before_us", "after_us", "ratio"])
        by_series = defaultdict(list)
        for (p, config, mode, size, lanes, order, method), values in samples.items():
            by_series[p, config, mode, lanes, order, method].append(
                (size, median(v for _, v in values)))
        for series, points in sorted(by_series.items()):
            points.sort()
            for (before, a), (after, b) in zip(points, points[1:]):
                writer.writerow((*series, before, after, a, b, b / a))
    # Plot each pass independently; six batches within a job are not six allocations.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    configs = ("default", "rd64", "rd128", "eager128", "neighbor64", "socket1m")
    if args.mechanism:
        configs = ("rd64", "rndv0", "sendonly", "noput")
    if args.network:
        configs = ("auto", "ib0")
    fig, axes = plt.subplots(2, 2 if args.mechanism else 3,
                             figsize=(11 if args.mechanism else 14, 8), constrained_layout=True)
    panels = [("collective", m, 0, 0) for m in ("MPI", "Bruck", "Locality", "Multi-lane")]
    panels += [("exchange", "Exchange", lanes, 1) for lanes in (1, 4)]
    if args.mechanism:
        panels = [("exchange", "Exchange", lanes, order) for lanes in (1, 4) for order in (0, 1)]
    for ax, (mode, method, lanes, order) in zip(axes.flat, panels):
        for index, config in enumerate(configs):
            for p in (1, 2):
                rows = sorted((k[3], median(v for _, v in values))
                              for k, values in samples.items()
                              if k[:3] == (p, config, mode) and k[4:] == (lanes, order, method))
                if rows:
                    x, y = zip(*rows)
                    ax.plot(x, y, color=f"C{index}", ls="-" if p == 1 else "--",
                            marker=".", label=config if p == 1 else None)
        ax.set_title(method if mode == "collective" else
                     f"Raw exchange, {lanes} lane(s), {'receive' if order else 'send'} first")
        ax.set_xscale("log", base=2)
        ax.set_yscale("log")
        ax.set_xlabel("Bytes per rank / exchange")
        ax.set_ylabel("Maximum rank batch mean (µs)")
        ax.grid(alpha=.2)
    axes[0, 0].legend(fontsize=8)
    fig.suptitle("Focused cliff diagnostics: solid pass 1, dashed reversed pass 2")
    fig.savefig(args.output / "cliffs.png", dpi=160)
    fig.savefig(args.output / "cliffs.pdf")
    plt.close(fig)
    print(f"Validated {len(samples)} timing groups; wrote {args.output}")


if __name__ == "__main__":
    main()
