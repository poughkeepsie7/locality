"""Shared plotting helpers for the message-size reproduction and extensions."""
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

COLORS = {
    "Bruck": "#2b719a",
    "Hierarchical": "#adc2d9",
    "Multi-lane": "#e58025",
    "Locality": "#f0bd83",
}
METHODS = ("MPI", *COLORS)


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def save(fig, directory, name):
    for extension in ("png", "pdf"):
        fig.savefig(directory / f"{name}.{extension}", dpi=180)
    plt.close(fig)


def style(ax, ylabel):
    ax.set_ylabel(ylabel)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#dadfe4", linewidth=0.8)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c1c8d0")
    ax.tick_params(length=0)
