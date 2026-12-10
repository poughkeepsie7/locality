#!/usr/bin/env python3
"""Plot verified 4-node, 4-ranks-per-node message-size sweeps."""
import argparse
from collections import defaultdict
from math import isfinite
from pathlib import Path
from statistics import median

from plot_common import COLORS, METHODS, np, plt, save, style, write_csv

SIZES = tuple(2**power for power in range(3, 21))
BATCHES = range(1, 8)
BASELINES = ("Bruck", "MPI")
COLORS = dict(COLORS, MPI="#303c4d")


def read_sweep(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    for marker in ("SIZE_SWEEP,4,4", "VERIFIED,4,4", "DONE,4,4"):
        if lines.count(marker) != 1:
            raise ValueError(f"{path}: expected one {marker} record")
    completed = []
    samples = {}
    for line in lines:
        if line.startswith("SIZE_VERIFIED,"):
            completed.append(int(line.split(",")[1]))
        if line.startswith("SIZE_RESULT,"):
            _, payload, iterations, batch, method, seconds = line.split(",")
            key = (int(payload), int(batch), method)
            iterations, seconds = int(iterations), float(seconds)
            if key in samples or iterations <= 0 or not isfinite(seconds) or seconds <= 0:
                raise ValueError(f"{path}: invalid timing record {line}")
            samples[key] = (iterations, seconds)
    expected = {(size, batch, method) for size in SIZES for batch in BATCHES for method in METHODS}
    if tuple(completed) != SIZES or samples.keys() != expected:
        raise ValueError(f"{path}: expected all 18 verified sizes with seven batches per algorithm")
    return samples


def plot_sweeps(paths, output):
    timings = defaultdict(list)
    speedups = defaultdict(list)
    raw = []
    expected_iterations = {}
    for path in paths:
        results = read_sweep(path)
        for (size, batch, method), (iterations, seconds) in sorted(results.items()):
            if expected_iterations.setdefault(size, iterations) != iterations:
                raise ValueError(f"{path}: inconsistent iteration count for {size} bytes")
            raw.append((path.stem, size, iterations, batch, method, seconds))
            timings[size, method].append(seconds * 1e6)
            if method in BASELINES:
                speedups[size, method].append(seconds / results[size, batch, "Locality"][1])

    fig, (latency, speedup) = plt.subplots(2, 1, figsize=(8.8, 7),
                                         sharex=True, constrained_layout=True)
    fig.suptitle("Allgather performance by message size\n4 nodes · 4 MPI ranks per node")
    labels = {"MPI": "MPI_Allgather", "Bruck": "Standard Bruck", "Locality": "Locality-aware Bruck"}
    summary = []
    for method, marker in zip(METHODS, "vo^sD"):
        values = [timings[size, method] for size in SIZES]
        medians = [median(batches) for batches in values]
        low, high = np.percentile(values, [25, 75], axis=1)
        latency.plot(SIZES, medians, marker=marker, markersize=3.5, color=COLORS[method],
                     label=labels.get(method, method))
        latency.fill_between(SIZES, low, high, color=COLORS[method], alpha=0.16)
        summary.extend((size, method, len(batches), middle, q1, q3)
                       for size, batches, middle, q1, q3 in zip(SIZES, values, medians, low, high))

    comparisons = []
    for method, marker in zip(BASELINES, "ov"):
        values = [speedups[size, method] for size in SIZES]
        medians = [median(pairs) for pairs in values]
        speedup.plot(SIZES, medians, marker=marker, markersize=3.5,
                     color=COLORS[method], label=f"vs. {labels[method]}")
        comparisons.extend((size, method, len(pairs), ratio)
                           for size, pairs, ratio in zip(SIZES, values, medians))

    latency.set_yscale("log")
    latency.legend(ncol=3, frameon=False, fontsize=9)
    speedup.axhline(1, color="#586779", linestyle="--", linewidth=1)
    speedup.legend(frameon=False, fontsize=9)
    # All sizes are powers of two, so log spacing gives equal width to each doubling.
    speedup.set_xscale("log")
    speedup.set_xticks([8, 64, 512, 4096, 32768, 262144, 1048576])
    speedup.set_xticklabels(["8 B", "64 B", "512 B", "4 KiB", "32 KiB", "256 KiB", "1 MiB"])
    speedup.set_xlabel("Message size contributed per rank")
    style(latency, "Median latency (µs)")
    style(speedup, "Locality-aware speedup (×)")

    output.mkdir(parents=True, exist_ok=True)
    save(fig, output, "message-size")
    write_csv(output / "message_size_samples.csv",
              ("job", "bytes_per_rank", "iterations", "batch", "algorithm", "time_s"), raw)
    write_csv(output / "message_size_summary.csv",
              ("bytes_per_rank", "algorithm", "batches", "median_us", "p25_us", "p75_us"), summary)
    write_csv(output / "message_size_speedup.csv",
              ("bytes_per_rank", "baseline", "paired_batches", "median_speedup"), comparisons)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+", help="Complete job-wide logs from submit.sh 4size")
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "figures-size")
    args = parser.parse_args()
    if len({path.stem for path in args.logs}) != len(args.logs):
        parser.error("Each PBS job may only be supplied once")
    try:
        plot_sweeps(args.logs, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
