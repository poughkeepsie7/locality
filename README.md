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

The current launcher restricts TCP to **`ib0` (IP over InfiniBand)**, with the original 64 KiB eager and initial rendezvous-fragment limits. Jobs **36042, 36043, and 36044** ran on three exclusive four-node allocations, each passing all 36 correctness cases. Timing includes local redistribution and final rank reordering; context setup is measured separately. The collective implementation and benchmark driver match the historical automatic-TCP runs.

![Allgather latency across balanced and uneven rank layouts with TCP restricted to ib0](reproduction/figures-uneven-ib0/uneven-latency.png)

Performance depends on both layout and payload. At 16 KiB per rank, MPI_Allgather is fastest in all eight tested layouts; radix-3 Bruck is faster than the single-leader baseline in those cases. Restricting TCP to `ib0` reduces radix-3 latency by **2.77–3.78×** in the four layouts containing a four-rank node. The `4+4+2+2` versus `3+3+3+3` latency ratio falls from **5.45×** historically to **1.47×** with `ib0`. Before/after transport ratios compare pooled medians from separate three-allocation cohorts; they are not paired-call speedups or confidence intervals.

[Extension algorithm and benchmark](reproduction/README-uneven.md) · [Transport correction and results](reproduction/README-uneven-ib0.md) · [Speedup figure](reproduction/figures-uneven-ib0/uneven-speedup.png) · [Summary CSV](reproduction/figures-uneven-ib0/uneven_summary.csv) · [Allocation metadata](reproduction/figures-uneven-ib0/uneven_jobs.csv)

| Dataset | Allocation jobs | Transport | Saved outputs |
| --- | --- | --- | --- |
| Reproduction: message-size sweep | 33897, 33899, 33901 | Automatic TCP selection | [figures-size](reproduction/figures-size/) |
| Current extension validation | 36042, 36043, 36044 | TCP restricted to `ib0` | [figures-uneven-ib0](reproduction/figures-uneven-ib0/) |
| Historical extension baseline | 35660, 35661, 35662 | Automatic TCP selection | [figures-uneven](reproduction/figures-uneven/) |
| Extension transport comparison | Both extension cohorts | Historical versus `ib0` | [figures-uneven-transport](reproduction/figures-uneven-transport/) |

The original reproduction graph retains its measured automatic-TCP configuration. The extension correction and the focused network controls are saved separately.

## Regenerate the figures

For a claim-by-claim map of the report's experiments, cluster rerun commands,
correctness checks, and a single command to validate all saved timing datasets,
see the [reproducibility and test guide](reproduction/README-validation.md).

Run from the repository root in Bash on Linux or WSL. Plotting requires Python 3, NumPy, and Matplotlib; an MPI installation or cluster allocation is unnecessary when using the saved logs.

```bash
git clone https://github.com/poughkeepsie7/locality.git
cd locality
python3 -m venv .venv
source .venv/bin/activate
python -m pip install numpy matplotlib

# Validate all saved timing datasets and compare regenerated CSVs.
python reproduction/verify_saved_results.py

# Reproduction: four nodes, four ranks per node, varying message size
python reproduction/plot_sizes.py \
  reproduction/33897.master.local.log \
  reproduction/33899.master.local.log \
  reproduction/33901.master.local.log

# Current extension: balanced and uneven layouts, TCP over ib0
python reproduction/plot_uneven.py \
  reproduction/36042.master.local.log \
  reproduction/36043.master.local.log \
  reproduction/36044.master.local.log

# Historical extension: automatic TCP selection
python reproduction/plot_uneven.py \
  reproduction/35660.master.local.log \
  reproduction/35661.master.local.log \
  reproduction/35662.master.local.log

# Historical versus corrected extension, using separate cohorts
python reproduction/compare_uneven_transport.py \
  --baseline reproduction/35660.master.local.log reproduction/35661.master.local.log reproduction/35662.master.local.log \
  --ib0 reproduction/36042.master.local.log reproduction/36043.master.local.log reproduction/36044.master.local.log
```

The plotters regenerate PNG/PDF figures and CSV tables in the directories listed above. Use `--output PATH` to save to another directory. The uneven plotter rejects pooling automatic-TCP and `ib0` logs. The validator runs eleven tests and checks ten saved datasets in a temporary directory without changing saved outputs; it does not collect new MPI measurements.

## Collect new measurements

The saved experiments use **Open MPI 2.1.1**, shared memory within nodes, and TCP between nodes. Collection requires an MPI compiler/runtime and a PBS cluster. The submission scripts also depend on the university environment, including its module setup, execution accounts, host configuration, and SSH access between allocated nodes.

Adapt the project paths, accounts, node requests, and MPI prefix to your cluster before submitting. From the configured cluster checkout:

```bash
# Four-node, four-rank-per-node message-size sweep
bash reproduction/submit.sh 4size

# After the pilot passes, collect three reproduction allocations.
bash reproduction/submit.sh 4size 4size 4size

# Collect three exclusive extension allocations; defaults to TCP over ib0.
for repeat in 1 2 3; do
  qsub reproduction/measure_uneven.pbs
done
```

Record each full job ID, monitor it with `qstat JOB_ID`, and inspect `reproduction/runs/JOB_ID.log`. Submit the reproduction repeats only after the pilot completes successfully. Each reproduction log must contain 18 `SIZE_VERIFIED` records, 630 `SIZE_RESULT` records, and end with `DONE,4,4`. Each extension log must contain 36 `VERIFIED` records, 672 `BATCH` records including setup, and end with `UNEVEN_COMPLETE`.

Both PBS workflows compile their code automatically. Run them from the configured cluster checkout, not an SSHFS mount on a workstation. Follow the [complete rerun and analysis procedure](reproduction/README-validation.md) for analyzing new job logs, the [reproduction guide](reproduction/README.md) for the pilot, and the [transport correction guide](reproduction/README-uneven-ib0.md) to select another interface or repeat the historical baseline. Working logs are ignored under `reproduction/runs/`; selected complete logs are retained directly in `reproduction/`.

## Interpreting the results

The reproduction and historical extension use unrestricted TCP interface selection; the current extension uses `ib0`. Separate controls link major performance cliffs to TCP eager-to-rendezvous thresholds and show that automatic selection across Ethernet and IP over InfiniBand substantially amplifies their latency penalties. A smaller rendezvous overhead remains after restricting the interface. Results depend on the tested network, MPI settings, payload, and rank layout.

- [Message-size threshold investigation](reproduction/README-cliffs.md)
- [Network-selection controls and traces](reproduction/README-progress.md)
- [Uneven-rank slowdown diagnosis](reproduction/README-uneven-diagnostic.md)

The diagnostic datasets are separate from the saved reproduction and extension results. Each main cohort has three independent allocations and seven timing batches per allocation. Diagnostic passes within one allocation do not establish cross-allocation stability. Coverage is limited to four nodes and, for the extension, up to four active ranks per node, eight timed layouts, and three payload sizes.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/collective/` | Collective implementations, including uneven-rank Allgather |
| `src/communicator/` | Communicator and locality support |
| `src/` | Additional MPI communication and utility code |
| `benchmarks/` | Standalone Bruck Allgather benchmark |
| `reproduction/` | Experiment guides, benchmark sources, PBS scripts, plotters, and selected logs |
| `reproduction/figures-size/` | Reproduction figures and CSV data |
| `reproduction/figures-uneven-ib0/` | Current extension validation figures and CSV data |
| `reproduction/figures-uneven/` | Historical automatic-TCP extension figures and CSV data |
| `reproduction/figures-uneven-transport/` | Historical versus corrected extension comparison |
| `reproduction/README-validation.md` | Saved-evidence validation and complete cluster rerun procedures |
| `prompts.md` | Selected project prompts |
