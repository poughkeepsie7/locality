# Investigating the message-size cliffs

The focused experiments identify the TCP eager-to-rendezvous transition as the trigger for the main cliffs. The relevant size is the **individual MPI message after aggregation**, not the bytes initially contributed by each rank. Collective algorithm selection determines where that transition appears on the per-rank payload axis.

**Follow-up:** the [network-selection investigation](README-progress.md) identifies unrestricted TCP use of unequal Ethernet and IPoIB interfaces as a major cause of the penalty's magnitude, and validates an `ib0`-only mitigation on the original four-node placement. The experiments below establish the threshold behavior and precede that finding.

## Experimental design

`cliffs.pbs` runs six controls on the same four hosts (`compute01`, `compute02`, `compute03`, `compute06`), with four core-bound ranks per host, explicit OB1 PML, and `self,vader,tcp` transports. Job **36023.master.local** repeats the controls in reverse configuration order in the same allocation. The two passes are repeat measurements, not independent allocations.

| Control | MPI Allgather | TCP eager limit | Rendezvous initial-fragment limit | Other change |
| --- | --- | --- | --- | --- |
| default | Default selector | 64 KiB | 64 KiB | None |
| rd64 | Recursive doubling | 64 KiB | 64 KiB | None |
| rd128 | Recursive doubling | 128 KiB | 128 KiB | None |
| eager128 | Recursive doubling | 128 KiB | 64 KiB | None |
| neighbor64 | Neighbor exchange | 64 KiB | 64 KiB | None |
| socket1m | Recursive doubling | 64 KiB | 64 KiB | Request 1 MiB TCP send/receive buffers |

The benchmark checks every element of each collective result against rank-coded input. It also measures isolated, bidirectional inter-node exchanges between rank pairs `rank ^ 4`, with one or four active ranks per host and both send-first and receive-first posting. Each point has three batches of 24 calls after five warm-up calls. Timings are the maximum rank batch mean. Inactive ranks join the barriers and reductions outside the timed exchange loop.

The fine-size grid brackets the expected thresholds by tens of bytes. This distinguishes a discontinuity from ordinary growth as a message doubles. The original reproduction benchmark and collective implementations are unchanged by these diagnostics.

## Why the thresholds differ between algorithms

For this 16-rank, four-ranks-per-node placement, let B be the initial bytes per rank.

| Algorithm | Inter-node message sizes | Expected first TCP crossing with a 64 KiB eager limit |
| --- | --- | --- |
| MPI recursive doubling | 4B, 8B | Near B = 8 KiB |
| MPI neighbor exchange | 2B in repeated rounds; initial B exchange is local | Near B = 32 KiB |
| Standard Bruck | 4B, 8B; some lower-stride traffic also crosses node boundaries | Near B = 8 KiB, with another round crossing near 16 KiB |
| Locality-aware Bruck | 4B on three active lanes per node | Near B = 16 KiB |
| Hierarchical Bruck | 4B, 8B on the leader | Near B = 8 KiB, then 16 KiB |
| Multi-lane hierarchical Bruck | B, 2B | Near B = 32 KiB, then 64 KiB |

The threshold includes protocol overhead. The tagged [OB1 send implementation](https://github.com/open-mpi/ompi/blob/v2.1.1/ompi/mca/pml/ob1/pml_ob1_sendreq.h) compares the packed payload with `btl_eager_limit - sizeof(mca_pml_ob1_hdr_t)`. Crossing that boundary changes the send path. Thus a cliff slightly below a nominal power of two is expected. These measurements bracket the boundary; they do not independently measure the installed header ABI.

The tagged [default Allgather selector](https://github.com/open-mpi/ompi/blob/v2.1.1/ompi/mca/coll/tuned/coll_tuned_decision_fixed.c) uses recursive doubling for a power-of-two communicator below 50,000 **total gathered bytes**, and neighbor exchange for an even communicator above that size. With 16 ranks contributing integers, the switch lies between 3,124 and 3,128 bytes per rank. This is far below the large 32 KiB cliff. The [Allgather implementations](https://github.com/open-mpi/ompi/blob/v2.1.1/ompi/mca/coll/base/coll_base_allgather.c) supply the message-size multipliers above. The installed baseline identifies itself as Open MPI 2.1.1; these source-based deductions use that upstream tag rather than a disassembly of the installed binary.

## Measured results

Job 36023 completed all 20 controls, giving 5,220 timed batches with full correctness checks. The ranges below span the two pass medians; they are not confidence intervals. Each within-pass ratio divides the median at the larger size by the median at the smaller size.

| Test | Adjacent payloads (bytes) | Before (µs) | After (µs) | Within-pass slowdown |
| --- | --- | --- | --- | --- |
| Default MPI | 32,736 → 32,768 | 518–578 | 5,140–5,232 | 9.06–9.93× |
| Forced recursive doubling, eager 64 KiB | 8,176 → 8,192 | 263–280 | 2,502–2,547 | 8.92–9.66× |
| Forced recursive doubling, eager 128 KiB | 16,368 → 16,384 | 428–437 | 4,695–4,768 | 10.75–11.15× |
| Locality-aware Bruck, eager 64 KiB | 16,368 → 16,384 | 650–690 | 1,893–1,971 | 2.85–2.91× |
| Locality-aware Bruck, eager 128 KiB | 32,736 → 32,768 | 1,218–1,232 | 3,510–3,525 | 2.86–2.88× |
| Raw exchange, eager 64 KiB | 65,472 → 65,504 | 122–124 | 1,478–1,569 | 11.96–12.91× |
| Raw exchange, eager 128 KiB | 131,008 → 131,040 | 214–215 | 2,129–2,879 | 9.93–13.39× |
| Raw exchange, eager 64 KiB, 1 MiB socket buffers | 65,472 → 65,504 | 125–128 | 1,600–1,658 | 12.83–12.96× |

Raw exchange rows use four active lanes per host and receive-first posting. The exchange byte counts are actual point-to-point payloads; the collective byte counts are initial contributions per rank. The raw cutoff is bracketed between 65,472 and 65,504 bytes at the default limit, and between 131,008 and 131,040 bytes when the eager limit doubles.

Forcing neighbor exchange reproduces the default MPI cliff at 32 KiB: the jump is 9.19–9.87× in its two passes. The default-selector source predicts its algorithm change between 3,124 and 3,128 bytes, where the measured default medians are 145 → 142 µs in pass 1; there is no comparable large discontinuity there.

![Focused threshold controls](figures-cliffs/cliffs.png)

The [saved log](36023.master.local.cliffs.log), [batch samples](figures-cliffs/samples.csv), [per-pass summaries](figures-cliffs/summary.csv), and [adjacent-size ratios](figures-cliffs/adjacent_ratios.csv) retain the underlying measurements.

## Interpretation and limits

Moving only the eager threshold moves the cliff to the predicted larger message size. Reproducing the jump with raw exchanges removes collective selection, final data rotation, and collective temporary-buffer allocation as necessary explanations. Increasing the requested socket buffers does not remove the threshold jump in the tested control.

The threshold trigger and the size of its latency penalty are separate questions. Posting order and the number of concurrent exchanges are associated with changes in the penalty under this benchmark's fixed method order. Those observations motivated the follow-up in `cliffs_mechanism.pbs`, which compares the baseline with a zero-byte rendezvous initial fragment, a send-only TCP capability mask, and a mask removing only emulated PUT. The send-only mask changes several capabilities, including in-place sends and emulated PUT; it cannot isolate PUT by itself. The no-PUT control removes only bit 2 from the recorded TCP capability mask (65595 → 65593).

An earlier follow-up, job **36024.master.local**, completed its first three controls but crashed with signal 11 when `btl_tcp_progress_thread=1` was enabled. The [failure log](36024.master.local.mechanism-failed.log) is preserved. This is an unsuccessful diagnostic control, not a measured improvement or a recommended workaround. The replacement job **36025.master.local** omits that setting and adds the no-PUT control.

Job 36025 completed all eight controls and correctness checks (1,440 timed batches). For four-lane, receive-first raw exchanges from 65,472 to 65,504 bytes:

| Control | Before, range of pass medians (µs) | After (µs) | Within-pass slowdown |
| --- | --- | --- | --- |
| Baseline | 124–124 | 1,543–1,772 | 12.41–14.30× |
| Zero-byte rendezvous initial fragment | 118–129 | 1,631–1,691 | 12.63–14.34× |
| Send-only capability mask | 124–130 | 2,021–2,155 | 15.55–17.43× |
| Remove only emulated PUT | 120–122 | 2,099–2,140 | 17.21–17.83× |

Thus neither the initial-fragment setting nor TCP's emulated PUT is necessary for the cliff in these exchanges. The data do not support either change as a remedy. The [follow-up log](36025.master.local.mechanism.log), [summaries](figures-cliff-mechanism/summary.csv), and [posting-order plots](figures-cliff-mechanism/cliffs.png) preserve these results. Eager-limit tuning moves the cliff rather than eliminating the long-message penalty; forcing recursive doubling actually brings the baseline cliff to smaller per-rank payloads in this placement.

At this stage the main remaining question was why the long-message path was so costly, especially with receive-first posting and concurrent lanes. The [subsequent shuffled-order, syscall-trace, and interface-isolation experiments](README-progress.md) substantially resolve this question by identifying a network-selection effect. A smaller residual rendezvous penalty remains; its precise split between handshake, TCP, and progress costs is not yet established.

Both experiments use fixed ascending size order and fixed method order. The reversed configuration pass checks drift across configurations, but does not randomize every measurement. CPU binding requests and memory-binding warnings are retained in the logs. No packet trace or per-phase internal MPI trace is collected. Consequently, a particular TCP acknowledgment, kernel scheduling, or MPI progress mechanism should only be claimed if separately demonstrated.

## Reproduce and analyze

From the university checkout, submit the first experiment with `qsub reproduction/cliffs.pbs`. Run the follow-up after it completes with `qsub reproduction/cliffs_mechanism.pbs`; avoid overlapping the jobs on these hosts. Use the job IDs printed by the submission wrapper.

From a Python environment containing matplotlib, run:

```bash
python reproduction/analyze_cliffs.py reproduction/36023.master.local.cliffs.log
python reproduction/analyze_cliffs.py --mechanism \
  --output reproduction/figures-cliff-mechanism \
  reproduction/36025.master.local.mechanism.log
```

The analyzer rejects incomplete jobs, missing controls, duplicate batches, and missing verification records. It writes raw samples, per-pass medians and batch ranges, adjacent-size ratios, and plots. `adjacent_ratios.csv` compares medians of batch means, not paired individual-call latencies. Keep the two passes separate when reporting repeatability.
