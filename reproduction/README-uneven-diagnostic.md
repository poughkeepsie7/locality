# Uneven-rank slowdown diagnostic

This experiment investigates the cause of the 16 KiB slowdown. It does not change `src/collective/uneven_allgather.c`, the original extension driver, or their production settings.

The separate harness includes the original driver's placement/correctness helpers and calls the original extension functions. Every payload and layout is compared element-for-element with MPI_Allgather before timing. All eight layouts from the extension are included.

## Controls

Each allocation runs two passes of the following controls. The second pass reverses control order. Layouts and payloads are shuffled with a recorded, pass-specific seed; all controls within a pass use the same ordering. The three methods rotate timing order by batch.

| Control | TCP interfaces | TCP eager limit | Initial rendezvous fragment limit |
| --- | --- | --- | --- |
| auto64 | Automatic, original default exclusions | 65,536 B | 65,536 B |
| ib064 | ib0 only | 65,536 B | 65,536 B |
| auto128 | Automatic, original default exclusions | 131,072 B | 65,536 B |
| ib0128 | ib0 only | 131,072 B | 65,536 B |

Only interface selection and the eager limit vary. OB1, self/vader/TCP, one TCP link per peer/interface, default MPI collective selection, source, core binding, and allocation are held constant. The automatic controls explicitly retain the original `127.0.0.1/8,sppp` exclusions. These are experimental interventions, not changes to the saved reproduction or extension.

Payloads per active rank are 1,024; 8,192; 12,288; 15,360; 16,320; 16,352; 16,368; 16,376; 16,380; 16,384; 16,388; 16,400; 16,448; 17,408; 21,824; 21,840; 21,844; 21,848; 24,576; 32,752; 32,768; 32,784; and 34,816 bytes. Each point has five warmups and three batches of 32 calls. The batch value is the slowest active rank's mean call latency, matching the original timing definition. Context setup is excluded.

## Predictions to test

For four nodes, the current radix-3 schedule sends a node's own initial block in each of its three outgoing exchanges. A node with k active ranks therefore sends messages of k times the contributed payload. Protocol headers reduce the effective eager payload threshold below the nominal limit.

- With the 64 KiB limit, nodes with four active ranks should cross near 16 KiB per rank; nodes with three near 21.33 KiB; nodes with two near 32 KiB.
- Doubling the eager limit should move the four-rank-node crossing to approximately 32 KiB. This intervention tests the protocol threshold separately from layout imbalance.
- Restricting TCP to ib0 tests whether mixed-network selection increases the penalty in this extension. It may reduce the jump without eliminating rendezvous overhead.
- A large jump that neither intervention moves or reduces would require further investigation of local collectives, lane ownership, and rank placement. This experiment does not collect per-phase timings or packet traces, so it cannot assign residual time to those mechanisms.

Do not infer a particular handshake, TCP acknowledgment, or lane bottleneck solely from an end-to-end latency jump.

## Run and analyze

From the university checkout:

```bash
qsub reproduction/uneven_diagnostic.pbs
```

Use the full printed job ID. The job requests exclusive use of the same four hosts as the saved extension (compute01–compute04), snapshots the compiled sources, and records their hashes, allocation, placement, interface states, and MCA control values. The output is `reproduction/runs/<job-id>.uneven-diag.log`.

A complete log ends with `UNEVEN_DIAG_DONE` and contains all eight control completions, 1,472 correctness records, and 13,248 timing batches. The analyzer rejects incomplete grids, duplicate batches, incorrect interface/eager controls, incorrect node-block sizes, and incomplete rank placement.

```bash
python reproduction/test_uneven_diagnostic.py
python reproduction/analyze_uneven_diagnostic.py reproduction/runs/<job-id>.uneven-diag.log
```

Outputs go to `reproduction/figures-uneven-diagnostic/`: raw samples, per-pass medians and quartiles, adjacent-size ratios, ratios between controls, and separate 16 KiB, 32 KiB, and wider-range latency plots. Control ratios divide per-pass medians; they are not medians of paired individual calls. The two passes share one allocation, and quartiles are descriptive batch variation rather than confidence intervals. Repeat in separate allocations before claiming cross-allocation stability.

## Launch history

- 36036.master.local stopped in the interface probe because `ip` was absent from the remote noninteractive PATH. No timings were collected.
- 36037.master.local stopped before mpirun because the cluster's older Bash treats an empty array as unbound under nounset. No timings were collected.
- 36038.master.local completed all eight controls; only the launch checks were corrected.


## Results: job 36038.master.local

The [saved log](36038.master.local.uneven-diag.log) passed the complete-grid validator: 13,248 timing batches and 1,472 correctness cases across eight controls. All eight controls completed on one exclusive allocation of compute01–compute04. The original extension source/header, driver, and PBS script were verified byte-for-byte against HEAD. No algorithm fix or production transport change was made.

### The eager threshold determines where the slowdown occurs

For `4+4+2+2`, automatic TCP with the 64 KiB eager limit increases from 366.7/378.6 microseconds at 16,368 bytes per rank to 1,673.3/1,522.1 microseconds at 16,376 bytes (pass 1/pass 2): 4.56x and 4.02x jumps. Each four-rank node's predicted outgoing payload grows from 65,472 to 65,504 bytes. An eight-byte change per rank is enough to trigger the discontinuity.

Doubling only the eager limit removes that large 16 KiB discontinuity and moves a large jump to the sampled 32,752 -> 32,768 byte interval. For the same layout with automatic TCP, latency increases from 640.9/684.9 to 2,529.0/2,472.6 microseconds: 3.95x/3.61x. This is causal evidence for the eager-to-rendezvous threshold rather than a smooth data-volume or general rank-imbalance cost. The rendezvous initial-fragment limit stays at 65,536 bytes throughout.

The balanced `3+3+3+3` control has no large jump near 16 KiB. With a 64 KiB eager limit, its jump instead appears between 21,824 and 21,840 bytes per rank, where three-rank node blocks grow from 65,472 to 65,520 bytes. Automatic-TCP latency rises from 364.3/427.2 to 1,889.9/1,875.2 microseconds. Increasing the eager limit removes that jump in this sampled interval as well. These observations support node-block message size as the predictor.

### Interface selection substantially amplifies the penalty

At exactly 16,384 bytes per rank, the following values are ranges of the TWO PASS MEDIANS, in microseconds. They are not confidence intervals.

| Layout | Automatic TCP, eager 64 KiB | ib0 only, eager 64 KiB | Automatic TCP, eager 128 KiB |
| --- | ---: | ---: | ---: |
| `3+3+3+3` | 289–313 | 286–304 | 286–302 |
| `4+2+1+1` | 1,016–1,070 | 268–309 | 246–253 |
| `4+3+3+2` | 1,153–1,175 | 374–384 | 331–343 |
| `4+4+2+2` | 1,535–1,645 | 450–457 | 360–389 |
| `4+4+3+1` | 1,524–1,640 | 461–467 | 371–393 |

Within-pass automatic/ib0 ratios span 3.00–3.99x across the four layouts containing a four-rank node. The balanced three-rank-node layout changes little by comparison. At the 16,368 -> 16,376 byte crossing in `4+4+2+2`, ib0-only still shows a smaller 1.31–1.36x jump, versus 4.02–4.56x under automatic selection.

Together with the earlier source/socket/interface investigation, this establishes that crossing the TCP protocol threshold triggers the major uneven-extension cliff and retaining automatic mixed-network selection substantially amplifies it. The same communication schedule and rank layout become much faster under the diagnostic interventions, so the large observed cliff cannot be explained by rank imbalance alone.

### Scope of the finding

These are two passes within ONE allocation; the reversed control order and shuffled payload/layout order test repeatability within that allocation. The data do not establish variation across independent allocations. They also do not reconstruct the exact socket choice for every extension message, or partition the residual latency among handshake, progress, local redistribution, copying, and lane ownership. A smaller protocol-related penalty remains with ib0-only. Neither this run nor its figures represent a production fix.

The [16 KiB plots](figures-uneven-diagnostic/uneven-diagnostic-16k.png), [32 KiB plots](figures-uneven-diagnostic/uneven-diagnostic-32k.png), [full-range plots](figures-uneven-diagnostic/uneven-diagnostic-full.png), [per-pass summaries](figures-uneven-diagnostic/summary.csv), [control ratios](figures-uneven-diagnostic/control_ratios.csv), and [adjacent-size ratios](figures-uneven-diagnostic/adjacent_ratios.csv) retain the evidence.
