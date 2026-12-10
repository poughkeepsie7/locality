# Uneven ranks per node extension

See the [reproducibility and test guide](README-validation.md) for all claimed
correctness checks, saved evidence, and commands to repeat both experiments.

The extension uses a count-specific context from `src/collective/uneven_allgather.h` for up to four shared-memory nodes. It assigns node IDs in order of the lowest active communicator rank on each node. Radix-3 Bruck starts with a node-local allgather, exchanges with node offsets 1 and 2 in round one, and exchanges with offset 3 in round two when there are four nodes. Each endpoint assigns the exchange index modulo its own node size. After each round, an in-place local `MPI_Allgatherv` shares exactly the newly received elements. The single-leader baseline uses a local gather, a leaders' `MPI_Allgatherv`, and a local broadcast. Both methods restore active communicator rank order before returning.

**Current launcher:** TCP is restricted to `ib0` by default, with the original 64 KiB eager limit. See the [transport correction and separate validation results](README-uneven-ib0.md). The historical results below used automatic TCP selection and remain unchanged.

## Current results: TCP over ib0

Jobs [36042](36042.master.local.log), [36043](36043.master.local.log), and
[36044](36044.master.local.log) each passed 36 correctness cases on separate
exclusive allocations. Their plots and tables are in
[figures-uneven-ib0/](figures-uneven-ib0/). At 16 KiB per active rank, MPI is
fastest in all eight layouts and radix-3 is faster than the single-leader
baseline in each. The `4+4+2+2` versus `3+3+3+3` radix-3 latency ratio is 1.47x
with ib0, compared with 5.45x in the historical automatic-TCP cohort.

Regenerate the current results from the repository root:

```bash
python reproduction/plot_uneven.py \
  reproduction/36042.master.local.log \
  reproduction/36043.master.local.log \
  reproduction/36044.master.local.log
```

The [correction guide](README-uneven-ib0.md) gives the per-layout results and
before/after comparison command. The original automatic-TCP tables below remain
historical evidence; use the ib0 dataset when describing the current launcher.

## Collect new extension measurements

From the cluster checkout, submit the separate benchmark with the university PBS wrapper.

```bash
cd /home/student4/BT2024135/locality
qsub reproduction/measure_uneven.pbs
```

The benchmark launches four core-bound ranks per node and keeps inactive ranks out of the timed communicator. It records each active rank's host, current CPU, and allowed CPU list. The correctness cases use interleaved communicator ranks across nodes and compare both implementations against `MPI_Allgather` on every active rank for all three payload sizes.

The expanded timing cases hold the total active rank count fixed within each of two groups.

| Active ranks | Balanced layout | Uneven layouts |
| --- | --- | --- |
| 8 | `2+2+2+2` | `3+2+2+1`, `3+3+1+1`, `4+2+1+1` |
| 12 | `3+3+3+3` | `4+3+3+2`, `4+4+2+2`, `4+4+3+1` |

All eight layouts run on each allocation at 8 B, 1 KiB, and 16 KiB per active rank. The four earlier correctness-only layouts are also checked. Each method runs 25 warmups and 1,000 timed calls per batch for seven batches. The batch value is the slowest active rank's mean latency per call. The log contains individual batches as well as the median and the bounds of the interquartile range in microseconds. Setup is measured in seven separate context creations per payload and includes communicator creation, schedule construction, and scratch allocation. The call timings include local redistribution and final rank reordering for the two custom methods.

The output is saved to `reproduction/runs/<job-id>.log`. A complete expanded run has 36 `VERIFIED` records, 672 `BATCH` records including setup, and ends with `UNEVEN_COMPLETE`. The PBS script requests exclusive use of compute01, compute02, compute03, and compute04. It records the allocation, source hashes, MPI configuration, and rank placement. Each allocation has a 40-minute walltime and a 30-minute benchmark timeout.

Submit three separate allocations through the university wrapper. Exclusive placement on the same four hosts prevents these jobs from sharing those hosts with each other or another PBS allocation.

```bash
for repeat in 1 2 3; do
  qsub reproduction/measure_uneven.pbs
done
```

Once all three jobs complete, supply their full IDs to the plotter.

```bash
python reproduction/plot_uneven.py \
  reproduction/runs/FIRST_JOB_ID.log \
  reproduction/runs/SECOND_JOB_ID.log \
  reproduction/runs/THIRD_JOB_ID.log
```

Historical logs default to `reproduction/figures-uneven/`; new ib0 logs default to `reproduction/figures-uneven-ib0/`. Explicit transport metadata prevents pooling different interface settings. `uneven-latency.png` and `.pdf` compare algorithms within the 8-rank and 12-rank groups. Bars show pooled batch medians, whiskers show batch quartiles, and dots show each allocation's median. `uneven-speedup.png` and `.pdf` show ratios paired within each allocation, layout, payload, and batch. Values greater than one favor radix-3 Bruck. Both figures have separate panels for the three payload sizes.

The CSVs retain individual batches, aggregate medians and quartiles, per-allocation medians, paired speedups, and job metadata. Setup samples are included as a separate method in the CSVs. Three allocations provide 21 batches per layout, payload, and method. Those batches represent three independent allocation runs. The plotter also supports the original two-layout dataset, and rejects incomplete logs, duplicate job IDs, or mismatched layout sets, iteration settings, source hashes, and hosts.

## Repeated allocations on expanded layouts

Jobs [35660](35660.master.local.log), [35661](35661.master.local.log), and [35662](35662.master.local.log) completed the expanded evaluation on exclusive allocations of compute01, compute02, compute03, and compute04. All three logs contain matching benchmark source hashes and settings. Each job passed 36 layout/payload correctness cases and ended with `UNEVEN_COMPLETE`. Across the three allocations, the dataset contains 1,512 collective timing batches and 504 context-setup samples. Each layout, payload, and method has 21 samples from three allocations.

Regenerate the saved outputs with

```bash
python reproduction/plot_uneven.py \
  reproduction/35660.master.local.log \
  reproduction/35661.master.local.log \
  reproduction/35662.master.local.log
```

The [latency figure](figures-uneven/uneven-latency.png) and [speedup figure](figures-uneven/uneven-speedup.png) cover all three payloads. The [summary CSV](figures-uneven/uneven_summary.csv) includes pooled batch medians, quartiles, and the range of allocation medians. The [per-allocation CSV](figures-uneven/uneven_per_job.csv) retains each run's statistics, and [job metadata](figures-uneven/uneven_jobs.csv) records hosts, exclusivity, settings, and source hashes.

At 16 KiB per rank, the medians in microseconds are as follows. Brackets in the radix-3 column show the minimum and maximum of the three allocation medians.

| Active layout | Radix-3 Bruck [allocation median range] | Single leader | MPI_Allgather |
| --- | ---: | ---: | ---: |
| `2+2+2+2` | 235.36 [228.06–249.89] | 892.52 | 214.09 |
| `3+2+2+1` | 247.16 [242.75–265.41] | 669.09 | 174.41 |
| `3+3+1+1` | 288.47 [263.06–295.17] | 756.63 | 224.65 |
| `4+2+1+1` | 1094.06 [1057.66–1095.56] | 1161.26 | 225.09 |
| `3+3+3+3` | 313.15 [297.51–352.07] | 1072.97 | 288.59 |
| `4+3+3+2` | 1083.25 [1077.87–1094.16] | 1840.47 | 274.15 |
| `4+4+2+2` | 1705.20 [1542.15–1749.03] | 2071.01 | 298.28 |
| `4+4+3+1` | 1688.02 [1644.34–1756.98] | 2057.30 | 309.25 |

The new measurements confirm correctness across the additional layouts and quantify performance sensitivity to rank distribution. At 16 KiB, changing the 12-rank layout from `3+3+3+3` to `4+4+2+2` increases radix-3 latency by about 5.45 times. MPI_Allgather is fastest among the three methods for every tested layout at that payload. Radix-3 is faster than the single-leader method in all eight 16 KiB cases. At 8 B, radix-3 achieves paired median speedups of approximately 1.09–1.22 over MPI on the four 12-rank layouts, while the single-leader method is faster there. The 8-rank small-message results depend on the particular layout.

These results establish the tested uneven-layout functionality and its performance tradeoffs. Measurements cover four nodes, up to four active ranks per node, eight timed layouts, and three payload sizes. Layout order is fixed across the runs. The batch quartiles describe the measured batches; allocation medians expose variation between runs. Setup is reported separately from collective latency.

## Original PBS results

[Job 33456](33456.master.local.log) verified both custom collectives against `MPI_Allgather` on all six layouts and all three payloads. The correctness-only layouts were `4`, `3+1`, `4+2+3`, and `1+4+2+3`. Open MPI 2.1.1 used shared memory within nodes and TCP between nodes. Open MPI reported a memory-binding warning. The recorded CPU masks confirm that active ranks on each node ran on distinct cores.

All values are medians in microseconds, with [Q1–Q3] from seven batches or seven setup samples.

| Active layout | Per rank | Radix-3 Bruck | Single leader | MPI_Allgather | Context setup |
| --- | --- | ---: | ---: | ---: | ---: |
| `3+3+3+3` | 8 B | 47.75 [46.89–48.09] | 36.83 [36.48–36.88] | 59.08 [59.04–59.17] | 1092.29 [1073.12–1130.57] |
| `3+3+3+3` | 1 KiB | 63.39 [62.71–63.57] | 63.16 [63.06–63.59] | 82.53 [82.31–82.68] | 1085.61 [1070.10–1090.21] |
| `3+3+3+3` | 16 KiB | 334.10 [332.43–334.80] | 1041.44 [1037.05–1044.37] | 263.68 [261.32–264.64] | 1085.64 [1079.92–1113.79] |
| `4+3+3+2` | 8 B | 47.00 [46.88–47.04] | 36.36 [36.12–36.48] | 57.12 [57.05–57.20] | 975.91 [955.14–1127.31] |
| `4+3+3+2` | 1 KiB | 78.07 [77.90–78.28] | 63.80 [63.79–63.97] | 79.27 [79.23–79.44] | 1031.06 [1015.11–1040.71] |
| `4+3+3+2` | 16 KiB | 1088.59 [1070.80–1113.90] | 1750.37 [1705.48–1822.98] | 283.06 [273.12–285.15] | 1097.21 [1082.10–1191.43] |

## Diagnosis of the 16 KiB slowdown

The separate [cause-only diagnostic](README-uneven-diagnostic.md) confirms a TCP eager-to-rendezvous threshold tied to the node-block message size, substantially amplified by automatic mixed-network selection. It compares interfaces and eager limits without changing this extension implementation or the saved extension figures. See that guide for the completed controls, numerical results, and limits of the finding.
