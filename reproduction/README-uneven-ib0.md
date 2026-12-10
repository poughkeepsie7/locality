# Uneven extension: ib0 transport correction

The uneven benchmark launcher now defaults to TCP over `ib0`, the cluster's IP-over-InfiniBand interface. This applies the interface restriction established by [the diagnostic experiment](README-uneven-diagnostic.md). It does not change the radix-3 or single-leader implementations, their benchmark driver, or the original saved figures.

The TCP eager and initial rendezvous-fragment limits remain 65,536 bytes. This corrects the expensive mixed-network path rather than moving its protocol threshold. A smaller eager-to-rendezvous penalty can remain, and this is not a claim that radix-3 beats MPI_Allgather at every size or layout.

## Launch settings and evidence

`measure_uneven.pbs` now:

- defaults `UNEVEN_TCP_INTERFACE` to `ib0` and verifies that interface is up on every allocated host;
- uses explicit OB1, self/vader/TCP, and 64 KiB eager/rendezvous-fragment settings;
- snapshots the original implementation, header, driver, and launcher before compiling;
- records `UNEVEN_TRANSPORT,tcp,ib0,65536,65536,ob1` and the source/launcher hashes in each log.

No system network settings or global MPI defaults change. The interface name is specific to this cluster. On another cluster, select the actual fast interface explicitly. A missing/down interface fails the job rather than silently falling back to automatic selection.

Submit from the university checkout:

```bash
qsub reproduction/measure_uneven.pbs
```

The university submission wrapper accepts a script path, not normal qsub option arguments. To repeat the historical automatic-TCP baseline, make a temporary PBS copy with an exported interface choice in its directives:

```bash
awk '/^#PBS -N/ {print; print "#PBS -v UNEVEN_TCP_INTERFACE=auto"; next} {print}' \
  reproduction/measure_uneven.pbs > reproduction/job_uneven_auto.pbs
qsub reproduction/job_uneven_auto.pbs
```

The generated `job_*.pbs` file is ignored. A real PBS client can instead use `qsub -v UNEVEN_TCP_INTERFACE=auto reproduction/measure_uneven.pbs`. For a different interface, use its name in place of `auto` in the PBS export.

## Keep baseline and corrected measurements separate

Historical automatic-TCP results stay in `figures-uneven/`. The updated plotter recognizes explicit transport metadata, rejects pooling different transports, labels new plots with their interface, and writes `uneven_transport.csv`. Its default output for explicitly recorded ib0 results is `figures-uneven-ib0/`.

```bash
python reproduction/test_uneven_transport.py
python reproduction/plot_uneven.py \
  reproduction/36042.master.local.log \
  reproduction/36043.master.local.log \
  reproduction/36044.master.local.log
python reproduction/compare_uneven_transport.py \
  --baseline reproduction/35660.master.local.log reproduction/35661.master.local.log reproduction/35662.master.local.log \
  --ib0 reproduction/36042.master.local.log reproduction/36043.master.local.log reproduction/36044.master.local.log
```

The comparison checks matching implementation/driver hashes, hosts, layouts, timing settings, and exclusive allocations. It allows the launcher hash to differ because transport selection is the intervention. Its figures/CSVs go to `figures-uneven-transport/`. Before/after ratios divide pooled medians from separate historical and new cohorts; they are not paired-call speedups or confidence intervals. The earlier within-allocation diagnostic supplies the controlled causal comparison.

## Validation allocations

Jobs [36042](36042.master.local.log), [36043](36043.master.local.log), and [36044](36044.master.local.log) all completed on separate exclusive allocations of compute01–compute04. Each passed all 36 correctness cases and recorded 672 batches, including setup. Together they contain 108 correctness cases, 1,512 collective timing batches, and 504 setup samples. Each timed layout/payload/method has 21 samples from three allocations. Implementation and benchmark-driver hashes match the historical extension byte-for-byte.

At 16 KiB per active rank, pooled radix-3 medians are:

| Layout | Historical automatic TCP (µs) | ib0 only (µs) | Ratio of pooled medians |
| --- | ---: | ---: | ---: |
| `2+2+2+2` | 235.36 | 214.17 | 1.10x |
| `3+2+2+1` | 247.16 | 247.25 | 1.00x |
| `3+3+1+1` | 288.47 | 272.48 | 1.06x |
| `4+2+1+1` | 1094.06 | 292.45 | 3.74x |
| `3+3+3+3` | 313.15 | 306.78 | 1.02x |
| `4+3+3+2` | 1083.25 | 391.58 | 2.77x |
| `4+4+2+2` | 1705.20 | 451.21 | 3.78x |
| `4+4+3+1` | 1688.02 | 462.62 | 3.65x |

The four layouts containing a four-rank node improve by 2.77–3.78x. Layouts without a four-rank node change much less, consistent with the diagnostic threshold mechanism. These are descriptive historical/new-cohort ratios, not contemporaneously paired measurements. Small-message variation and cross-allocation differences should be read from the per-job medians and batch quartiles.

This corrects the major transport penalty. It does not eliminate the smaller rendezvous overhead or guarantee parity with MPI_Allgather. The original automatic-TCP figures and the cause-only diagnostic remain unchanged.

Saved outputs: [ib0 latency](figures-uneven-ib0/uneven-latency.png), [ib0 speedup](figures-uneven-ib0/uneven-speedup.png), [transport metadata](figures-uneven-ib0/uneven_transport.csv), [before/after graph](figures-uneven-transport/uneven-transport-comparison.png), and [numerical comparison](figures-uneven-transport/comparison.csv).
