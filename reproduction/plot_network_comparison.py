#!/usr/bin/env python3
"""Focused automatic-TCP versus ib0-only views of the saved network controls."""
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "figures-network-comparison"
COLORS = {"auto": "#245ba8", "ib0": "#d66b19"}
LABELS = {"auto": "Automatic TCP selection", "ib0": "TCP restricted to ib0"}


def save(fig, name):
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / (name + ".png"), dpi=170)
    fig.savefig(OUT / (name + ".pdf"))
    plt.close(fig)


def main():
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False})
    with (ROOT / "figures-network/summary.csv").open() as f:
        raw = list(csv.DictReader(f))
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.3), constrained_layout=True)
    for ax, lanes in zip(axes, (1, 4)):
        for config in ("auto", "ib0"):
            for p in (1, 2):
                rows = sorted((int(r["bytes"]), float(r["median_batch_mean_us"]) / 1000)
                              for r in raw if r["config"] == config and r["pass"] == str(p)
                              and r["lanes"] == str(lanes) and r["mode"] == "recvfirst")
                if len(rows) != 4: raise ValueError("Incomplete raw comparison")
                x, y = zip(*rows)
                ax.plot(x, y, color=COLORS[config], ls="-" if p == 1 else "--",
                        marker="o", ms=4, label=LABELS[config] if p == 1 else None)
        ax.set_title(f"{lanes} active lane{'s' if lanes > 1 else ''} per host")
        ax.set_xscale("log", base=2)
        ax.set_yscale("log")
        ax.set_xticks([65536, 131072], ["64 KiB", "128 KiB"])
        ax.set_xlabel("Actual point-to-point payload")
        ax.set_ylabel("Exchange latency (ms)")
        ax.grid(alpha=.2)
    axes[0].legend(fontsize=9)
    fig.suptitle("Raw receive-first exchanges: interface selection dominates the large penalty\n"
                 "2 hosts; solid = pass 1, dashed = pass 2 in the same allocation", fontsize=12)
    save(fig, "raw-auto-vs-ib0")

    with (ROOT / "figures-network-cliffs/summary.csv").open() as f:
        data = list(csv.DictReader(f))
    lookup = {(int(r["pass"]), r["config"], int(r["bytes"]), r["method"]): float(r["median_us"])
              for r in data if r["mode"] == "collective"}
    sizes = sorted({k[2] for k in lookup})
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.3), constrained_layout=True)
    for config in ("auto", "ib0"):
        for p in (1, 2):
            opts = dict(color=COLORS[config], ls="-" if p == 1 else "--", marker=".")
            for ax, method in zip(axes[:2], ("MPI", "Locality")):
                ax.plot(sizes, [lookup[p, config, b, method] / 1000 for b in sizes],
                        label=LABELS[config] if p == 1 else None, **opts)
            axes[2].plot(sizes, [lookup[p, config, b, "MPI"] / lookup[p, config, b, "Locality"]
                                 for b in sizes], **opts)
    for ax in axes:
        ax.set_xscale("log", base=2)
        ax.set_xticks([4096, 8192, 16384, 32768, 65536], ["4", "8", "16", "32", "64"])
        ax.set_xlabel("Payload per rank (KiB)")
        ax.grid(alpha=.2)
    for ax in axes[:2]:
        ax.set_yscale("log")
        ax.set_ylabel("Collective latency (ms)")
    axes[0].set_title("MPI_Allgather")
    axes[1].set_title("Original locality-aware Bruck")
    axes[2].set_title("Locality-aware speedup over MPI")
    axes[2].set_ylabel("MPI median / locality-aware median")
    axes[2].axhline(1, color="#555555", lw=1)
    axes[2].text(0.03, 0.96, "Above 1: locality-aware is faster",
                 transform=axes[2].transAxes, va="top", fontsize=9)
    axes[0].legend(fontsize=8)
    fig.suptitle("Original balanced reproduction: 4 hosts × 4 ranks\n"
                 "Solid = pass 1, dashed = pass 2; speedup uses ratios of per-pass medians", fontsize=12)
    save(fig, "collectives-auto-vs-ib0")


if __name__ == "__main__": main()
