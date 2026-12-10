#!/usr/bin/env python3
"""Validate the report's saved experiments and compare regenerated CSV tables."""
import csv
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent.parent
REPRO = ROOT / "reproduction"

# Each analyzer validates its input before producing tables and figures.
EXPERIMENTS = (
    ("figures-size", "plot_sizes.py", (), (
        "33897.master.local.log", "33899.master.local.log", "33901.master.local.log")),
    ("figures-uneven", "plot_uneven.py", (), (
        "35660.master.local.log", "35661.master.local.log", "35662.master.local.log")),
    ("figures-cliffs", "analyze_cliffs.py", (), ("36023.master.local.cliffs.log",)),
    ("figures-cliff-mechanism", "analyze_cliffs.py", ("--mechanism",), (
        "36025.master.local.mechanism.log",)),
    ("figures-progress", "analyze_progress.py", (), ("36028.master.local.progress.log",)),
    ("figures-network", "analyze_progress.py", ("--network",), (
        "36033.master.local.network.log",)),
    ("figures-network-cliffs", "analyze_cliffs.py", ("--network",), (
        "36034.master.local.netcliffs.log",)),
    ("figures-uneven-diagnostic", "analyze_uneven_diagnostic.py", (), (
        "36038.master.local.uneven-diag.log",)),
    ("figures-uneven-ib0", "plot_uneven.py", (), (
        "36042.master.local.log", "36043.master.local.log", "36044.master.local.log")),
    ("figures-uneven-transport", "compare_uneven_transport.py", (
        "--baseline", REPRO / "35660.master.local.log", REPRO / "35661.master.local.log",
        REPRO / "35662.master.local.log", "--ib0"), (
        "36042.master.local.log", "36043.master.local.log", "36044.master.local.log")),
)


def run(*args):
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=True)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


def main():
    run(REPRO / "test_uneven_diagnostic.py")
    run(REPRO / "test_uneven_transport.py")
    tables = 0
    with tempfile.TemporaryDirectory(prefix="locality-validation-") as scratch:
        for directory, script, flags, logs in EXPERIMENTS:
            output = Path(scratch) / directory
            run(REPRO / script, *flags, *(REPRO / log for log in logs), "--output", output)
            saved = {path.name for path in (REPRO / directory).glob("*.csv")}
            generated = {path.name for path in output.glob("*.csv")}
            if not saved or saved != generated:
                raise ValueError(f"{directory}: CSV file set differs: {saved ^ generated}")
            for name in sorted(saved):
                # Compare cell contents, allowing platform-specific line endings.
                if read_csv(REPRO / directory / name) != read_csv(output / name):
                    raise ValueError(f"{directory}/{name}: regenerated CSV differs")
                tables += 1
            print(f"PASS {directory}: {len(saved)} CSV tables match", flush=True)
    print(f"PASS: eleven validator tests and {len(EXPERIMENTS)} saved datasets; "
          f"{tables} CSV tables match. No new MPI measurements were collected.")


if __name__ == "__main__":
    main()
