# Locality-aware Allgather reproduction

See the [reproducibility and test guide](README-validation.md) for the report's
claim-to-evidence map and a single command to validate the saved experiments.

The reproduction is the message-size performance graph measured on **four nodes with four MPI processes per node** (16 ranks total). The extension is the **uneven-rank-per-node Allgather** experiment, documented in [README-uneven.md](README-uneven.md).

## Saved graph and data

The reproduction outputs are in `figures-size/`:

- `message-size.png` and `message-size.pdf`: latency and locality-aware speedup versus contributed message size.
- `message_size_samples.csv`: individual timing batches, retaining the PBS job ID.
- `message_size_summary.csv`: medians and quartiles for each size and algorithm.
- `message_size_speedup.csv`: speedup ratios paired within each job, size, and batch.

The benchmark compares MPI_Allgather, standard Bruck, locality-aware Bruck, hierarchical Bruck, and multi-lane hierarchical Bruck. It uses Open MPI 2.1.1 with shared memory within nodes and TCP between nodes. Every algorithm passes a full-buffer correctness check before timing. The saved baseline uses unrestricted TCP selection; the network-selection controls below are separate measurements.

## Regenerate locally

From the checkout root in Bash (Linux or WSL):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install matplotlib numpy
python reproduction/plot_sizes.py reproduction/33897.master.local.log reproduction/33899.master.local.log reproduction/33901.master.local.log
```

The saved graph combines these three allocation logs. Pass `--output PATH` to use a separate output directory. Plotting helpers live in `plot_common.py`.

For the uneven-rank extension, run:

```bash
python reproduction/plot_uneven.py reproduction/356{60,61,62}.master.local.log
```

The command above regenerates the **original automatic-TCP extension baseline**. The current extension launcher restricts TCP to `ib0` and keeps the original 64 KiB eager limit. Its independently validated results are saved separately:

| Dataset | Saved inputs | Output directory |
| --- | --- | --- |
| Original extension baseline, automatic TCP | Jobs 35660, 35661, 35662 | `figures-uneven/` |
| Corrected extension, TCP over ib0 | Jobs 36042, 36043, 36044 | `figures-uneven-ib0/` |
| Historical baseline versus corrected extension | Both sets above | `figures-uneven-transport/` |

Regenerate the corrected extension graphs with:

```bash
python reproduction/plot_uneven.py reproduction/360{42,43,44}.master.local.log
```

The plotter records the interface in the new outputs and rejects pooling different transports. The four-node, four-process message-size reproduction remains in `figures-size/` with its original measurements.

See [README-uneven.md](README-uneven.md) for layouts and benchmark details, and the [ib0 correction guide](README-uneven-ib0.md) for the measured improvement, before/after plotting command, cluster submissions, and instructions to rerun the automatic-TCP baseline.

## Collect measurements

Run cluster submissions from the university login node in `/home/student4/BT2024135/locality`. The scripts require Bash, PBS, the Open MPI 2.1.1 module, `setfacl`, and passwordless SSH between allocated nodes for the PBS execution account. Update the project path, account, node requests, and MPI prefix when moving to another cluster. The university wrapper routes jobs through `student3`; record the full job IDs printed by submission and inspect them with `qstat`.

### Four-node, four-process message-size sweep

From the university cluster checkout, submit one pilot job.

```bash
bash reproduction/submit.sh 4size
```

The job uses the same four hosts and Open MPI transports as the original four-node run. It verifies four ranks on distinct physical cores on one socket per node, and sweeps all 18 powers of two from 8 B through 1 MiB contributed per rank in the same allocation. At 1 MiB per rank, the gathered buffer is 16 MiB per rank. Each of the five algorithms must pass a full-buffer check at every size. Each job records seven batches per algorithm and size. The timed calls per batch are capped at 1,000 and decrease with payload size to a minimum of 10. The iteration count is identical for the five algorithms at each size.

Use the printed job ID with `qstat` and inspect `reproduction/runs/<job-id>.log`. A complete run contains 18 `SIZE_VERIFIED` records and ends with `DONE,4,4`. Once the pilot completes, submit three repeat jobs with `bash reproduction/submit.sh 4size 4size 4size`. Record the three full job IDs. The plotter works with one complete pilot log or multiple complete repeat logs.

```bash
python reproduction/plot_sizes.py reproduction/runs/<job-id>.log
```

Replace `<job-id>` with the actual ID. For the final plot, pass all three repeat logs as separate arguments. The plot and CSVs go to `reproduction/figures-size/` by default. The top panel shows median latency and interquartile ranges. The bottom panel uses the median of speedup ratios paired within each job, size, and batch. The samples CSV retains job IDs so results can be compared between allocations.


### Interpreting unexpected performance cliffs

Focused controls identify the TCP eager-to-rendezvous transition as the trigger for the main cliffs. With a 64 KiB eager limit, forced recursive doubling crosses near 8 KiB contributed per rank, locality-aware Bruck near 16 KiB, and default MPI's neighbor exchange near 32 KiB, reflecting their different aggregated message sizes. Doubling the eager limit moves the tested crossings to twice the payload. Raw inter-node exchanges reproduce the discontinuity without collective logic or buffer rotation. See the [threshold investigation](README-cliffs.md).

Further controls identify unrestricted TCP selection across 1 Gb/s Ethernet and 40 Gb/s IP over InfiniBand as a major cause of the large latency penalty. Specifying TCP alone leaves both networks eligible. In a four-node validation, restricting TCP to `ib0` reduces default MPI's 32 KiB latency from 5.26–5.28 ms to 0.93–1.00 ms, and locality-aware Bruck's 16 KiB latency from about 1.89 ms to 0.79–0.80 ms. A smaller rendezvous penalty remains. The earlier saved measurements used unrestricted TCP; the new interface controls are a separate dataset. See the [network-selection investigation, traces, and rerun instructions](README-progress.md).

## Save new results

Working logs remain ignored under `reproduction/runs/`. Copy only the selected complete job-wide logs into `reproduction/`, then pass those explicit logs to the appropriate plotter. Keep unrelated allocations and transport controls separate. Files directly under `reproduction/` with a `.log` suffix can be committed without changing the ignore rules.

For the separate investigation of the uneven extension's 16 KiB slowdown, see the [cause-only diagnostic](README-uneven-diagnostic.md). The diagnostic and historical results are preserved. The current extension launcher uses the separately validated [ib0 correction](README-uneven-ib0.md); the extension algorithm is unchanged.
