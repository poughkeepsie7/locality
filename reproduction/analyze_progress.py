#!/usr/bin/env python3
"""Validate randomized transport diagnostics and retain individual-call timings."""
import argparse
import csv
from collections import defaultdict
from math import isfinite
from pathlib import Path
from statistics import mean, median

CONFIGS = ("base", "lp1", "tick1", "noyield", "cache0")
MODES = ("sendfirst", "recvfirst", "pingpong", "oneway")
SIZES = (65472, 65504, 131008, 131040)


def read(path, configs=CONFIGS):
    control = None
    finished = set()
    samples = {}
    resources = []
    cases = set()
    verified = False
    lines = path.read_text().splitlines()
    # Require every timing control below. Trace failure after all controls
    # does not invalidate independently complete timing/correctness records.
    for line in lines:
        if line.startswith("PROGRESS_CONTROL,"):
            if control is not None:
                raise ValueError("Overlapping controls")
            _, p, config = line.split(",")
            control = (int(p), config)
            cases = set()
            verified = False
        elif line.startswith("PROGRESS_CONTROL_DONE,"):
            _, p, config = line.split(",")
            if control != (int(p), config) or not verified or control in finished:
                raise ValueError("Invalid control completion")
            expected_cases = {(b, l, m) for b in SIZES for l in (1, 4) for m in MODES}
            if cases != expected_cases:
                raise ValueError("Missing verified cases")
            finished.add(control)
            control = None
        elif control is not None and line.startswith("CASE_DONE,"):
            _, b, l, m = line.split(",")
            case = (int(b), int(l), m)
            if case in cases:
                raise ValueError("Duplicate case")
            cases.add(case)
        elif control is not None and line == "PROGRESS_VERIFIED":
            verified = True
        elif control is not None and line.startswith("PROGRESS,"):
            _, b, l, m, batch, iteration, *values = line.split(",")
            key = (*control, int(b), int(l), m, int(batch), int(iteration))
            times = tuple(map(float, values))
            if key in samples or len(times) != 4 or not all(isfinite(v) and v >= 0 for v in times) or times[0] <= 0:
                raise ValueError("Invalid or duplicate timing")
            samples[key] = times
        elif control is not None and line.startswith("RESOURCE,"):
            resources.append((*control, *line.split(",")[1:]))
    expected = {(p, c, b, l, m, batch, i)
                for p in (1, 2) for c in configs for b in SIZES for l in (1, 4)
                for m in MODES for batch in range(3) for i in range(32)}
    if control is not None or finished != {(p, c) for p in (1, 2) for c in configs} or samples.keys() != expected:
        raise ValueError("Missing controls or timing records")
    if len(resources) != len(configs) * 960:
        raise ValueError(f"Incorrect resource record count: {len(resources)}")
    return samples, resources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "figures-progress")
    parser.add_argument("--network", action="store_true")
    args = parser.parse_args()
    configs = ("auto", "eth0", "ib0", "ranked") if args.network else CONFIGS
    samples, resources = read(args.log, configs)
    args.output.mkdir(parents=True, exist_ok=True)
    header = ["pass", "config", "bytes", "lanes", "mode"]
    with (args.output / "samples.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header + ["batch", "iteration", "max_total_us", "max_post1_us", "max_post2_us", "max_wait_us"])
        for k, v in sorted(samples.items()): w.writerow((*k, *v))
    with (args.output / "resources.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pass", "config", "rank", "bytes", "lanes", "mode", "batch",
                    "wall_us", "cpu_us", "voluntary_switches", "involuntary_switches"])
        w.writerows(resources)
    batches = defaultdict(list)
    for k, v in samples.items(): batches[k[:-1]].append(v)
    groups = defaultdict(list)
    for k, values in batches.items(): groups[k[:-1]].append(tuple(mean(v[i] for v in values) for i in range(4)))
    with (args.output / "summary.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header + ["median_batch_mean_us", "min_batch_mean_us", "max_batch_mean_us",
                             "median_post1_us", "median_post2_us", "median_wait_us"])
        for k, v in sorted(groups.items()):
            total = [x[0] for x in v]
            w.writerow((*k, median(total), min(total), max(total),
                        *(median(x[i] for x in v) for i in range(1, 4))))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 4, figsize=(16, 7), constrained_layout=True)
    for lane_index, lanes in enumerate((1, 4)):
        for mode_index, mode in enumerate(MODES):
            ax = axes[lane_index, mode_index]
            for ci, config in enumerate(configs):
                for p in (1, 2):
                    ys = [median(v[0] for v in groups[p, config, b, lanes, mode]) for b in SIZES]
                    ax.plot(SIZES, ys, color=f"C{ci}", ls="-" if p == 1 else "--", marker=".",
                            label=config if p == 1 else None)
            ax.set_title(f"{mode}, {lanes} lane(s)/host")
            ax.set_yscale("log")
            ax.set_xscale("log", base=2)
            ax.set_xticks([65536, 131072], ["64 KiB", "128 KiB"])
            ax.set_xlabel("Actual exchange payload")
            ax.set_ylabel("Median batch mean (µs)")
            ax.grid(alpha=.2)
    axes[0, 0].legend(fontsize=8)
    fig.suptitle("Shuffled transport cases: solid pass 1, dashed pass 2\nPing-pong measures a round trip; other modes measure one exchange")
    fig.savefig(args.output / "progress.png", dpi=150)
    fig.savefig(args.output / "progress.pdf")
    plt.close(fig)
    print(f"Validated {len(samples)} call records, {len(resources)} resource records")


if __name__ == "__main__": main()
