#!/usr/bin/env python3
"""Compare complete uneven-rank benchmark allocations with matching layouts."""
import argparse
import csv
import re
from collections import defaultdict
from math import isfinite
from pathlib import Path
from statistics import median

from plot_common import np, plt, save, style, write_csv

PAYLOADS = (8, 1024, 16384)
METHODS = ("Bruck", "Leader", "MPI")
LABELS = {"Bruck": "Radix-3 locality-aware", "Leader": "Single leader", "MPI": "MPI_Allgather"}
COLORS = {"Bruck": "#286b98", "Leader": "#db862e", "MPI": "#364152"}


def read_job(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines.count("UNEVEN_COMPLETE") != 1:
        raise ValueError(f"{path}: expected one UNEVEN_COMPLETE record")
    config = (1000, 25, 7)
    layouts, samples, verified, placements = {}, {}, set(), defaultdict(list)
    for row in csv.reader(lines):
        if not row:
            continue
        if row[0] == "UNEVEN_CONFIG":
            config = tuple(map(int, row[1:]))
        elif row[0] == "LAYOUT":
            _, name, size, actual = row
            counts = tuple(map(int, actual.split("+")))
            expected = tuple(map(int, name.split("+")))
            expected += (0,) * (4 - len(expected))
            if name in layouts or counts != expected or sum(counts) != int(size):
                raise ValueError(f"{path}: invalid or duplicate layout {name}")
            layouts[name] = int(size)
        elif row[0] == "PLACEMENT":
            placements[row[1]].append(row)
        elif row[0] == "VERIFIED":
            key = (row[1], int(row[2]))
            if key in verified:
                raise ValueError(f"{path}: duplicate correctness record {key}")
            verified.add(key)
        elif row[0] == "BATCH":
            _, layout, payload, method, batch, microseconds = row
            key = (layout, int(payload), method, int(batch))
            value = float(microseconds)
            if key in samples or not isfinite(value) or value <= 0:
                raise ValueError(f"{path}: invalid or duplicate batch {key}")
            samples[key] = value
    if len(config) != 3 or any(value <= 0 for value in config):
        raise ValueError(f"{path}: invalid iteration, warmup, or batch configuration")
    expected_verified = {(layout, payload) for layout in layouts for payload in PAYLOADS}
    if not layouts or verified != expected_verified:
        raise ValueError(f"{path}: incomplete correctness checks")
    for layout, size in layouts.items():
        rows = placements[layout]
        if len(rows) != size or {int(row[2]) for row in rows} != set(range(size)):
            raise ValueError(f"{path}: incomplete rank placement for {layout}")
        locations = {(row[6], int(row[7])) for row in rows}
        if len(locations) != size:
            raise ValueError(f"{path}: active ranks share a CPU for {layout}")
    timed = {key[0] for key in samples}
    expected_samples = {
        (layout, payload, method, batch)
        for layout in timed for payload in PAYLOADS
        for method in (*METHODS, "Setup") for batch in range(1, config[2] + 1)
    }
    if not timed or not timed.issubset(layouts) or samples.keys() != expected_samples:
        raise ValueError(f"{path}: incomplete timing batches")
    hosts = tuple(sorted({row[6] for rows in placements.values() for row in rows}))
    exclusive = any(re.search(r"Resource_List\.place\s*=.*\bexcl\b", line) for line in lines)
    hashes = {}
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64})\s+(.+)", line)
        if match:
            hashes[Path(match[2]).name] = match[1]
    return samples, layouts, config, hosts, exclusive, hashes


def read_transport(path):
    """Legacy saved jobs used automatic TCP and the original 64 KiB limits."""
    rows = [row for row in csv.reader(path.read_text().splitlines())
            if row and row[0] == "UNEVEN_TRANSPORT"]
    if not rows:
        return ("tcp", "auto", "65536", "65536", "ob1"), False
    if len(rows) != 1 or len(rows[0]) != 6:
        raise ValueError(f"{path}: missing or duplicate transport fields")
    _, protocol, interface, eager, rendezvous, pml = rows[0]
    if protocol != "tcp" or not re.fullmatch(r"[a-zA-Z0-9_.:-]+", interface):
        raise ValueError(f"{path}: invalid TCP transport")
    if int(eager) <= 0 or int(rendezvous) < 0 or pml != "ob1":
        raise ValueError(f"{path}: invalid transport limits or PML")
    return (protocol, interface, eager, rendezvous, pml), True


def summarize(values):
    q1, q3 = np.percentile(values, [25, 75])
    return median(values), float(q1), float(q3)


def plot_jobs(paths, output):
    timings, per_job, speedups = defaultdict(list), defaultdict(list), defaultdict(list)
    raw, job_rows = [], []
    reference = None
    transport_rows = []
    explicit_transport = False
    for path in paths:
        samples, layouts, config, hosts, exclusive, hashes = read_job(path)
        timed = tuple(layout for layout in layouts if any(key[0] == layout for key in samples))
        transport, recorded = read_transport(path)
        explicit_transport |= recorded
        signature = (timed, config, hosts, hashes, transport)
        if reference is not None and signature != reference:
            raise ValueError(f"{path}: layouts, settings, hosts, source hashes, or TCP transports differ between jobs")
        reference = signature
        job = path.stem
        transport_rows.append((job, *transport))
        job_rows.append((job, "+".join(hosts), exclusive, *config,
                         hashes.get("measure_uneven.cpp", ""), hashes.get("uneven_allgather.c", "")))
        for (layout, payload, method, batch), value in samples.items():
            timings[layout, payload, method].append(value)
            per_job[job, layout, payload, method].append(value)
            raw.append((job, layout, layouts[layout], payload, method, batch, value))
            if method in ("Leader", "MPI"):
                ratio = value / samples[layout, payload, "Bruck", batch]
                speedups[layout, payload, method].append(ratio)

    summary_rows = []
    for key, values in timings.items():
        job_medians = [median(per_job[(path.stem, *key)]) for path in paths]
        summary_rows.append((*key, len(paths), len(values), *summarize(values),
                             min(job_medians), max(job_medians)))
    per_job_rows = [(*key, len(values), *summarize(values)) for key, values in per_job.items()]
    speedup_rows = [(*key, len(paths), len(values), *summarize(values))
                    for key, values in speedups.items()]

    groups = sorted({layouts[layout] for layout in timed})
    width = 0.24
    for kind in ("latency", "speedup"):
        fig, axes = plt.subplots(len(groups), len(PAYLOADS), squeeze=False,
                                 figsize=(14, 3.3 * len(groups) + 1.5))
        for row, total in enumerate(groups):
            group = [layout for layout in timed if layouts[layout] == total]
            x = np.arange(len(group))
            for column, payload in enumerate(PAYLOADS):
                ax = axes[row, column]
                if kind == "latency":
                    for index, method in enumerate(METHODS):
                        values = [timings[layout, payload, method] for layout in group]
                        middle, low, high = np.array([summarize(value) for value in values]).T
                        positions = x + (index - 1) * width
                        ax.bar(positions, middle, width, color=COLORS[method], label=LABELS[method],
                               yerr=np.array([middle - low, high - middle]), capsize=3)
                        for job_index, path in enumerate(paths):
                            offset = (job_index - (len(paths) - 1) / 2) * width / (len(paths) + 1)
                            medians = [median(per_job[path.stem, layout, payload, method]) for layout in group]
                            ax.scatter(positions + offset, medians, s=12, color="#111111", zorder=4)
                    ax.set_yscale("log")
                    ylabel = "Median latency (µs)"
                else:
                    for method, marker in (("MPI", "o"), ("Leader", "s")):
                        values = [speedups[layout, payload, method] for layout in group]
                        middle, low, high = np.array([summarize(value) for value in values]).T
                        ax.plot(x, middle, marker=marker, color=COLORS[method], label=f"vs. {LABELS[method]}")
                        ax.fill_between(x, low, high, color=COLORS[method], alpha=0.15)
                    ax.axhline(1, color="#737373", linestyle="--", linewidth=1)
                    ylabel = "Radix-3 speedup (×)"
                size_label = "8 B" if payload == 8 else f"{payload // 1024} KiB"
                ax.set_title(f"{total} active ranks · {size_label} per rank")
                ax.set_xticks(x)
                ax.set_xticklabels(group, rotation=15)
                ax.set_xlabel("Active ranks per node")
                style(ax, ylabel)
        handles, labels = axes[0, 0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.94), ncol=3, frameon=False)
        allocation_label = "allocation" if len(paths) == 1 else "allocations"
        transport_label = f" · TCP {transport[1]}" if explicit_transport else ""
        fig.suptitle(f"Uneven-rank Allgather across {len(paths)} {allocation_label}{transport_label}", fontsize=16)
        caption = "Latency axes use log scales. Whiskers show batch quartiles; dots show allocation medians."
        if kind == "speedup":
            caption = "Ratios pair methods within each allocation and batch; shading shows batch quartiles."
        fig.text(0.5, 0.025, caption, ha="center", fontsize=10)
        fig.subplots_adjust(top=0.85, bottom=0.14, hspace=0.55, wspace=0.35)
        output.mkdir(parents=True, exist_ok=True)
        save(fig, output, f"uneven-{kind}")
        plt.close(fig)

    write_csv(output / "uneven_samples.csv",
              ("job", "layout", "active_ranks", "bytes_per_rank", "method", "batch", "time_us"), raw)
    write_csv(output / "uneven_summary.csv",
              ("layout", "bytes_per_rank", "method", "jobs", "batches", "median_us", "p25_us", "p75_us",
               "min_job_median_us", "max_job_median_us"), summary_rows)
    write_csv(output / "uneven_per_job.csv",
              ("job", "layout", "bytes_per_rank", "method", "batches", "median_us", "p25_us", "p75_us"), per_job_rows)
    write_csv(output / "uneven_speedup.csv",
              ("layout", "bytes_per_rank", "baseline", "jobs", "paired_batches", "median_speedup", "p25", "p75"), speedup_rows)
    write_csv(output / "uneven_jobs.csv",
              ("job", "hosts", "exclusive", "iterations", "warmups", "batches", "driver_sha256", "collective_sha256"), job_rows)

    if explicit_transport:
        write_csv(output / "uneven_transport.csv",
                  ("job", "protocol", "interface", "eager_bytes", "rendezvous_fragment_bytes", "pml"), transport_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, help="Defaults to a separate directory for explicitly recorded transports")
    args = parser.parse_args()
    if len({path.stem for path in args.logs}) != len(args.logs):
        parser.error("Each allocation may only be supplied once")
    try:
        transport, recorded = read_transport(args.logs[0])
        if args.output is None:
            suffix = f"-{transport[1]}" if recorded else ""
            args.output = Path(__file__).parent / f"figures-uneven{suffix}"
        plot_jobs(args.logs, args.output)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
