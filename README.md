# Locality-aware MPI Allgather

An experimental study of MPI Allgather algorithms and how their performance depends on message size, communication locality, and the distribution of ranks across nodes. The repository includes collective implementations, cluster benchmark scripts, saved measurement logs, plots, and CSV results.

The **reproduction** measures Allgather on **four nodes with four MPI processes per node** (16 ranks total), varying the message contributed by each rank. The **extension** evaluates balanced and uneven rank distributions across four nodes.

## Reproduction: message-size sweep

The benchmark compares five methods:

- `MPI_Allgather`
- Standard Bruck
- Locality-aware Bruck
- Hierarchical Bruck
- Multi-lane hierarchical Bruck

Messages range from **8 B to 1 MiB per rank** across 18 powers of two. Every method passes a full-buffer correctness check before timing. The saved results combine three allocation runs, with seven timing batches per method and message size in each run.

![Allgather latency and locality-aware speedup on four nodes with four ranks per node](reproduction/figures-size/message-size.png)

[Experiment guide](reproduction/README.md) · [PDF figure](reproduction/figures-size/message-size.pdf) · [Summary CSV](reproduction/figures-size/message_size_summary.csv) · [Paired speedups](reproduction/figures-size/message_size_speedup.csv)

## Extension: uneven ranks per node

The extension compares a locality-aware radix-3 Bruck implementation, a single-leader baseline, and `MPI_Allgather`. It tests eight balanced and uneven layouts in groups of **8 or 12 active ranks**, at **8 B, 1 KiB, and 16 KiB per active rank**. Examples include `2+2+2+2`, `4+2+1+1`, `3+3+3+3`, and `4+4+3+1`.

Three exclusive four-node allocations passed all 36 correctness cases per allocation. Timing includes local redistribution and final rank reordering; context setup is measured separately.

![Allgather latency across balanced and uneven rank layouts](reproduction/figures-uneven/uneven-latency.png)

Performance depends on both layout and payload. At 16 KiB per rank, MPI_Allgather is fastest in all eight tested layouts; radix-3 Bruck is faster than the single-leader baseline in those cases. See the extension guide for the full results and measurement limits.

[Extension guide](reproduction/README-uneven.md) · [Speedup figure](reproduction/figures-uneven/uneven-speedup.png) · [Summary CSV](reproduction/figures-uneven/uneven_summary.csv) · [Allocation metadata](reproduction/figures-uneven/uneven_jobs.csv)

## Regenerate the figures

For a claim-by-claim map of the report's experiments, cluster rerun commands,
correctness checks, and a single command to validate all saved timing datasets,
see the [reproducibility and test guide](reproduction/README-validation.md).

Run from the repository root in Bash on Linux or WSL. Plotting requires Python 3, NumPy, and Matplotlib; an MPI installation or cluster allocation is unnecessary when using the saved logs.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install numpy matplotlib

# Reproduction: four nodes, four ranks per node, varying message size
python reproduction/plot_sizes.py \
  reproduction/33897.master.local.log \
  reproduction/33899.master.local.log \
  reproduction/33901.master.local.log

# Extension: balanced and uneven active-rank layouts
python reproduction/plot_uneven.py \
  reproduction/35660.master.local.log \
  reproduction/35661.master.local.log \
  reproduction/35662.master.local.log
```

These commands regenerate PNG/PDF figures and CSV tables in `reproduction/figures-size/` and `reproduction/figures-uneven/`. Use `--output PATH` to save to another directory.

## Collect new measurements

The saved experiments use **Open MPI 2.1.1**, shared memory within nodes, and TCP between nodes. Collection requires an MPI compiler/runtime and a PBS cluster. The submission scripts also depend on the university environment, including its module setup, execution accounts, host configuration, and SSH access between allocated nodes.

Adapt the project paths, accounts, node requests, and MPI prefix to your cluster before submitting. From the configured cluster checkout:

```bash
# Four-node, four-rank-per-node message-size sweep
bash reproduction/submit.sh 4size

# Uneven-rank extension
qsub reproduction/measure_uneven.pbs
```

Follow the [reproduction guide](reproduction/README.md) and [extension guide](reproduction/README-uneven.md) for complete submission, correctness, completion, and repeated-allocation procedures. Working logs are written under the ignored `reproduction/runs/` directory; selected complete logs are retained directly in `reproduction/`.

## Interpreting the results

The saved baseline measurements use unrestricted TCP interface selection. Separate controls link major performance cliffs to TCP eager-to-rendezvous thresholds and show that automatic selection across Ethernet and IP over InfiniBand substantially amplifies their latency penalties. Results depend on the tested network, MPI settings, payload, and rank layout.

- [Message-size threshold investigation](reproduction/README-cliffs.md)
- [Network-selection controls and traces](reproduction/README-progress.md)
- [Uneven-rank slowdown diagnosis](reproduction/README-uneven-diagnostic.md)

The diagnostic datasets are separate from the saved reproduction and extension results.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/collective/` | Collective implementations, including uneven-rank Allgather |
| `src/communicator/` | Communicator and locality support |
| `src/` | Additional MPI communication and utility code |
| `benchmarks/` | Standalone Bruck Allgather benchmark |
| `reproduction/` | Experiment guides, benchmark sources, PBS scripts, plotters, and selected logs |
| `reproduction/figures-size/` | Reproduction figures and CSV data |
| `reproduction/figures-uneven/` | Extension figures and CSV data |
