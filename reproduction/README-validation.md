# Reproduce the experiments and check the report's tests

This guide maps the project's experiments and correctness checks to committed
code, raw evidence, and runnable commands. It covers the original message-size
sweep, the historical uneven-rank baseline, the current ib0 extension validation,
and the diagnostic controls. The current extension results and historical
transport comparison are documented in the [ib0 guide](README-uneven-ib0.md).
The reproduction is the four-node, four-ranks-per-node message-size sweep.
The extension is the uneven-rank-per-node experiment.

## Check the saved evidence locally

From a fresh checkout, in Bash on Linux or WSL:

```bash
git clone https://github.com/poughkeepsie7/locality.git
cd locality
python3 -m venv .venv
source .venv/bin/activate
python -m pip install numpy matplotlib
python reproduction/verify_saved_results.py
```

The final command runs six diagnostic-validator tests and five transport-metadata tests,
validates all ten saved datasets (including the ib0 correction and before/after comparison), regenerates their figures and tables
in a temporary directory, and compares every generated CSV cell with the
committed tables. It exits nonzero on a failed test, rejected log, or differing
table. Temporary outputs are removed automatically; saved results are preserved.
No MPI runtime or cluster allocation is needed for this check.

The six diagnostic tests accept a complete synthetic diagnostic log and reject an
incomplete log, a missing batch, a duplicate batch, an incorrect interface, and
an incorrect node-block size. Run them alone with:

```bash
python reproduction/test_uneven_diagnostic.py
python reproduction/test_uneven_transport.py
```

The five transport tests check legacy metadata, explicit ib0 metadata, duplicate or invalid settings, and rejection of pooled automatic/ib0 measurements.

This local check verifies the saved evidence and analysis. To repeat the MPI
correctness and performance experiments on hardware, use the cluster procedures
below. Those correctness checks execute inside each benchmark before timing.

## Report claims and committed evidence

| Report experiment or check | Driver / cluster launcher | Saved evidence and expected coverage | Detailed procedure |
| --- | --- | --- | --- |
| Reproduction: full-buffer integer correctness on every rank, five methods, 18 sizes from 8 B to 1 MiB | [measure.cpp](measure.cpp), [measure.pbs](measure.pbs), [submit.sh](submit.sh) | Jobs [33897](33897.master.local.log), [33899](33899.master.local.log), [33901](33901.master.local.log): 18 `SIZE_VERIFIED` and 630 `SIZE_RESULT` records each; three allocations, seven batches per size/method | [Reproduction guide](README.md) |
| Historical automatic-TCP extension: radix-3 and single-leader results match MPI_Allgather, including interleaved communicator ranks | [measure_uneven.cpp](measure_uneven.cpp), [measure_uneven.pbs](measure_uneven.pbs), [implementation](../src/collective/uneven_allgather.c) | Jobs [35660](35660.master.local.log), [35661](35661.master.local.log), [35662](35662.master.local.log): 36 `VERIFIED` and 672 `BATCH` records each, including setup; three allocations | [Extension guide](README-uneven.md) |
| Fine-size thresholds, forced recursive doubling / neighbor exchange, doubled eager limit, raw exchanges, larger socket buffers | [measure_cliffs.cpp](measure_cliffs.cpp), [cliffs.pbs](cliffs.pbs) | [36023](36023.master.local.cliffs.log): 20 completed controls, 5,220 timing batches, two passes in one allocation | [Threshold guide](README-cliffs.md) |
| Zero-byte rendezvous fragment, send-only capabilities, removal of emulated PUT | [measure_cliffs.cpp](measure_cliffs.cpp), [cliffs_mechanism.pbs](cliffs_mechanism.pbs) | [36025](36025.master.local.mechanism.log): eight completed controls, 1,440 timing batches, two passes | [Mechanism controls](README-cliffs.md) |
| Posting/progress controls and CPU/resource checks supporting the network diagnosis | [measure_progress.cpp](measure_progress.cpp), [progress.pbs](progress.pbs) | [36028](36028.master.local.progress.log): 30,720 completed call records and 4,800 resource records; later optional tracing failed | [Progress guide](README-progress.md) |
| Two-rank syscall trace: Ethernet and IPoIB connections, control/data connection selection | [trace_progress.pbs](trace_progress.pbs) | [36032](36032.master.local.trace.log), [eager trace](traces-progress/36032-65472.txt), [long-message trace](traces-progress/36032-65504.txt) | [Trace procedure and limits](README-progress.md) |
| Raw network intervention: automatic, Ethernet-only, IPoIB-only, explicit interface rankings | [network_progress.pbs](network_progress.pbs) | [36033](36033.master.local.network.log): eight controls, 24,576 call records, two passes | [Network controls](README-progress.md) |
| Four-node validation of automatic TCP versus ib0-only on the reproduction's collective placement | [network_cliffs.pbs](network_cliffs.pbs) | [36034](36034.master.local.netcliffs.log): eight completed controls, two passes | [Four-node validation](README-progress.md) |
| Uneven diagnostic: interface/eager interventions with shuffled layout/size order and reversed control order | [measure_uneven_diagnostic.cpp](measure_uneven_diagnostic.cpp), [uneven_diagnostic.pbs](uneven_diagnostic.pbs) | [36038](36038.master.local.uneven-diag.log): eight control completions, 1,472 correctness cases, 13,248 timing batches, two passes | [Uneven diagnostic guide](README-uneven-diagnostic.md) |
| Extension transport correction: default ib0 with the original 64 KiB eager limit, unchanged collective/driver | [measure_uneven.pbs](measure_uneven.pbs), [plot_uneven.py](plot_uneven.py) | Jobs [36042](36042.master.local.log), [36043](36043.master.local.log), [36044](36044.master.local.log): 108 correctness cases and 2,016 batches including setup across three exclusive allocations; separate `figures-uneven-ib0/` outputs | [ib0 correction guide](README-uneven-ib0.md) |
| Historical versus ib0 extension comparison, matching source/hosts/layouts/timing settings | [compare_uneven_transport.py](compare_uneven_transport.py) | Original jobs 35660–35662 versus ib0 jobs 36042–36044; separate `figures-uneven-transport/` outputs; ratios of pooled cohort medians | [Comparison and limitations](README-uneven-ib0.md) |

The ten locally validated datasets are the two historical main sweeps, six timing
diagnostics, the three-allocation ib0 extension validation, and its historical before/after comparison. The syscall traces are separate structural evidence; the CSV
check does not interpret their socket sequences or use trace durations as
unbiased performance measurements.

## Collect the reproduction and extension again

The committed PBS scripts compile their drivers and implementations with
`mpicc` / `mpic++`; there is no separate manual build step. They target the
university cluster's Open MPI 2.1.1 module and installation prefix. Prepare
passwordless inter-node SSH for the execution account and a shared checkout
accessible to that account. The reproduction wrapper requires `setfacl` and
routes through the university submission account. Adapt the hardcoded checkout
paths, account access, MPI prefix, and PBS host requests for another cluster.

The reproduction requests compute01, compute02, compute04, and compute06;
the extension requests exclusive compute01 through compute04. Both launch
16 core-bound ranks, four per node. The drivers record/check CPU placement.
Memory-binding warnings are retained; verified memory binding is not claimed.

From the configured university checkout:

```bash
cd /home/student4/BT2024135/locality
mkdir -p reproduction/runs

# Reproduction pilot; record the full job ID printed by the wrapper.
bash reproduction/submit.sh 4size
qstat FULL_JOB_ID
```

After the pilot finishes, inspect `reproduction/runs/FULL_JOB_ID.log`.
Require 18 `SIZE_VERIFIED` records, 630 `SIZE_RESULT` records,
`VERIFIED,4,4`, and final `DONE,4,4`. A completed pilot can be analyzed alone.
For the final three-allocation sweep, submit three repeats:

```bash
bash reproduction/submit.sh 4size 4size 4size
```

Record each full job ID and wait for all three complete logs. Collect three
extension allocations separately (the current launcher uses ib0; see the [transport correction](README-uneven-ib0.md) to repeat the historical automatic-TCP baseline):

```bash
for repeat in 1 2 3; do
  qsub reproduction/measure_uneven.pbs
done
```

Require 36 `VERIFIED` records, 672 `BATCH` records, and final
`UNEVEN_COMPLETE` in each `reproduction/runs/FULL_JOB_ID.log`.
The 36 cases are 12 layouts times three payloads (8 B, 1 KiB, 16 KiB).
Eight layouts are timed: `2+2+2+2`, `3+2+2+1`, `3+3+1+1`, `4+2+1+1`,
`3+3+3+3`, `4+3+3+2`, `4+4+2+2`, and `4+4+3+1`.
The correctness-only layouts are `4`, `3+1`, `4+2+3`, and `1+4+2+3`.
Both custom methods must match MPI_Allgather on every active rank in each case.
Inactive ranks stay outside the active communicator. Setup is measured separately.

Analyze the completed logs, replacing the IDs with the actual printed IDs:

```bash
python reproduction/plot_sizes.py \
  reproduction/runs/REPRO_JOB_1.log \
  reproduction/runs/REPRO_JOB_2.log \
  reproduction/runs/REPRO_JOB_3.log
python reproduction/plot_uneven.py \
  reproduction/runs/EXT_JOB_1.log \
  reproduction/runs/EXT_JOB_2.log \
  reproduction/runs/EXT_JOB_3.log
```

The output directories are `figures-size/` and, for historical logs, `figures-uneven/` under
`reproduction/`. New ib0 extension logs default to `figures-uneven-ib0/`; either command accepts `--output PATH`. The detailed guides
describe timing counts, paired speedups, and allocation metadata. The current
extension plots include all three payload sizes; the 16 KiB comparison is a
subset of that dataset.

To regenerate the saved historical extension and its comparison with the current
ib0 cohort, use the explicit commands below. Do not pass both transports to a
single `plot_uneven.py` invocation.

```bash
python reproduction/plot_uneven.py \
  reproduction/35660.master.local.log \
  reproduction/35661.master.local.log \
  reproduction/35662.master.local.log
python reproduction/plot_uneven.py \
  reproduction/36042.master.local.log \
  reproduction/36043.master.local.log \
  reproduction/36044.master.local.log
python reproduction/compare_uneven_transport.py \
  --baseline reproduction/35660.master.local.log reproduction/35661.master.local.log reproduction/35662.master.local.log \
  --ib0 reproduction/36042.master.local.log reproduction/36043.master.local.log reproduction/36044.master.local.log
```

The comparison outputs go to `reproduction/figures-uneven-transport/`. Its ratios
divide pooled cohort medians from separate allocations. Within-cohort algorithm
speedups in `uneven_speedup.csv` are paired by allocation, layout, size, and batch;
these are different comparisons. Keep complete logs and transport metadata when
retaining new runs, and use `--output PATH` to analyze new runs separately from
the committed results.

## Repeat the diagnostic tests

Submit these from the same configured university checkout, **one at a time**,
waiting for each to finish and inspecting its log before submitting the next:

```bash
qsub reproduction/cliffs.pbs
qsub reproduction/cliffs_mechanism.pbs
qsub reproduction/progress.pbs
qsub reproduction/network_progress.pbs
qsub reproduction/network_cliffs.pbs
qsub reproduction/uneven_diagnostic.pbs
```

This list is a submission order, not a batch of concurrent jobs. Run
`qstat FULL_JOB_ID` to monitor each job. Logs are under `reproduction/runs/`
with suffixes `.cliffs.log`, `.mechanism.log`, `.progress.log`, `.network.log`,
`.netcliffs.log`, and `.uneven-diag.log`, respectively. Each detailed guide
above specifies its completeness requirements. To analyze new diagnostic logs,
use the corresponding command below with its new path.

For the separate syscall trace, first stage the login node's existing executable
on the shared filesystem, then submit the trace job:

```bash
cp "$(command -v strace)" reproduction/runs/strace-tool
chmod +x reproduction/runs/strace-tool
qsub reproduction/trace_progress.pbs
```

The trace job produces `reproduction/runs/FULL_JOB_ID.trace.log` ending in
`PROGRESS_TRACE_DONE`, plus `strace-65472.txt` and `strace-65504.txt` in
`reproduction/runs/FULL_JOB_ID.trace/`. Review connection addresses against the
recorded interfaces as described in the [network guide](README-progress.md).

Regenerate the saved diagnostic analyses individually with:

```bash
python reproduction/analyze_cliffs.py reproduction/36023.master.local.cliffs.log
python reproduction/analyze_cliffs.py --mechanism \
  --output reproduction/figures-cliff-mechanism reproduction/36025.master.local.mechanism.log
python reproduction/analyze_progress.py reproduction/36028.master.local.progress.log
python reproduction/analyze_progress.py --network \
  --output reproduction/figures-network reproduction/36033.master.local.network.log
python reproduction/analyze_cliffs.py --network \
  --output reproduction/figures-network-cliffs reproduction/36034.master.local.netcliffs.log
python reproduction/analyze_uneven_diagnostic.py reproduction/36038.master.local.uneven-diag.log

# Focused views derived from the network and network-cliff summaries above
python reproduction/plot_network_comparison.py
```

The focused views are written to `reproduction/figures-network-comparison/` as
`raw-auto-vs-ib0` and `collectives-auto-vs-ib0`, each in PNG and PDF formats.
The script reads the saved summary CSVs at fixed paths; regenerate those with
the commands above first. These are views of existing controls, not additional
allocation runs, and are not a separate dataset in the ten-dataset CSV check.

To reproduce the diagnostic range table, use the summary's `Bruck` rows at 16,384 bytes per rank
for controls `auto64`, `ib064`, and `auto128`, taking the minimum and maximum
of the two pass medians and rounding to whole microseconds. For the current
historical-versus-ib0 extension table, use `figures-uneven-transport/comparison.csv`,
select `Bruck` at 16,384 bytes per rank, and retain its ratio of pooled medians.
The diagnostic ranges and the three-allocation cohort comparison summarize
different experiments.

Each main sweep has three independent allocations. Each saved diagnostic has
two passes within one allocation; these passes do not establish cross-allocation
stability. The failed progress-thread control in job 36024 is preserved as a
failure, and the completed timing phase of job 36028 is validated separately
from its failed optional tracing phase. Neither is counted as a successful
end-to-end trace. Keep failed jobs and transport interventions separate from
the saved baseline datasets when retaining new results.

## Validate the ib0 transport correction

The launcher now defaults to ib0 with the original 64 KiB eager limit. Jobs 36042, 36043, and 36044 validate this setting in three exclusive allocations. See [the correction guide](README-uneven-ib0.md) for the completed coverage, results, automatic-TCP override, and comparison limitations. The saved-evidence command above checks the separate `figures-uneven-ib0/` and `figures-uneven-transport/` CSVs as well as every historical dataset. The extension implementation and original driver remain unchanged.
