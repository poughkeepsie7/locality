# Why the long-message path was expensive

**The large penalty is substantially caused by unrestricted TCP selection across two unequal networks.** The compute nodes expose both 1 Gb/s Ethernet (`eth0`, MTU 1500) and 40 Gb/s IP over InfiniBand (`ib0`, MTU 65520). Specifying `--mca btl self,vader,tcp` selects TCP but does not select one of these physical networks. Restricting TCP to `ib0` removes most of the excess latency in the raw exchanges and substantially reduces the original four-node collective cliffs. It does not remove all rendezvous overhead.

## Evidence chain

1. A transport-only benchmark shuffled the complete cases using seed 1 and seed 2 in two passes, also reversing configuration order. It tested both posting orders, ping-pong, and one-way traffic with one and four active lanes per host. All timing/correctness controls in job **36028.master.local** completed: 30,720 individual-call records across 960 batches, plus 4,800 rank resource records. The job subsequently failed when starting its separate tracing phase; those completed timing controls remain usable and are validated independently by the analyzer.
2. The latency increase was almost entirely in `MPI_Waitall`, rather than send/receive posting. Changing the low-priority progress ratio to 1, the event tick to 1 µs, disabling CPU yielding, and disabling the TCP receive cache did not eliminate it. For the four-lane receive-first baseline at 65,504 bytes, process CPU time closely matched wall time and there were no voluntary context switches across the recorded batches. This weakens an explanation based on sleeping or CPU descheduling; it does not exclude interrupt or kernel effects.
3. A separate two-rank syscall trace, job **36032.master.local**, recorded actual connections to **both** `10.1.1.12` (Ethernet) and `10.1.2.12` (IPoIB). The eager-only run used an IPoIB connection for payloads. In the long-message run, a rendezvous envelope used an Ethernet connection while the recorded PUT/data exchange used an IPoIB connection. This shows distinct connection selection across protocol phases; it does **not** establish that every long payload is sent on Ethernet. The separate untraced intervention below establishes the performance consequence of retaining the slow interface.
4. Job **36033.master.local** compared automatic selection, Ethernet-only, IPoIB-only, and explicit interface rankings in one allocation. All eight controls passed correctness checks, producing 24,576 call records across 768 batches. Both IPoIB-only and explicit rankings sharply reduced the long-message penalty; Ethernet-only was slow on both sides of the eager threshold.
5. Job **36034.master.local** repeated automatic versus IPoIB-only selection on the original four-host, four-ranks-per-host collective placement. Both passes and all eight controls passed correctness checks. The improvement therefore extends beyond the transport microbenchmark.

The main timing experiment used `compute01` and `compute02`, four core-bound ranks per host. The four-node validation added `compute03` and `compute06`. No system network settings, MTUs, kernel parameters, or production benchmark defaults were changed.

## Isolating the networks

These are four-lane, receive-first raw exchanges in job 36033. Values are the range of the **two pass medians of three batch means**. They are not confidence intervals. Each batch mean averages 32 per-call maximum-rank timings. The 32-byte size change brackets the eager threshold.

| TCP selection | 65,472 bytes (µs) | 65,504 bytes (µs) |
| --- | --- | --- |
| Automatic | 139–142 | 2,972–3,149 |
| Ethernet only (`eth0`) | 2,824–3,213 | 4,129–5,264 |
| IPoIB only (`ib0`) | 126–141 | 256–270 |
| Explicit interface rankings | 131–156 | 274–297 |

IPoIB-only is **11.0–12.3× faster** than automatic selection at 65,504 bytes in these paired passes. The remaining threshold jump is about **1.82–2.15×**, rather than **20.96–22.61×** under automatic selection.

The ranking control sets `btl_tcp_latency_ib0=1`, `btl_tcp_bandwidth_ib0=40000`, `btl_tcp_latency_eth0=100`, and `btl_tcp_bandwidth_eth0=1000`. These are MPI selection hints; the latency numbers are priorities rather than measured microseconds. Because this control changes both bandwidth and latency hints, it cannot identify which hint alone accounts for the improvement. The physical link-speed readings are nominal rates, not measured TCP throughput.

![Interface isolation](figures-network/progress.png)

## Validation on the original collectives

Job 36034 holds the 64 KiB eager limit, default MPI Allgather selector, placement, and benchmark source constant. Only `btl_tcp_if_include=ib0` changes. Values span the two pass medians of three batches, with 24 calls per batch.

| Collective and payload per rank | Automatic TCP selection | IPoIB-only TCP |
| --- | --- | --- |
| Default MPI, 32 KiB | 5.26–5.28 ms | 0.93–1.00 ms |
| Locality-aware Bruck, 16 KiB | 1.888–1.890 ms | 0.790–0.803 ms |
| Default MPI, 64 KiB | 6.67–6.88 ms | 1.327–1.330 ms |
| Locality-aware Bruck, 64 KiB | 6.21–6.23 ms | 2.50–2.54 ms |

At the original 32 KiB MPI cliff, forcing IPoIB improves latency by **5.28–5.65×**. Across the adjacent 32,736 → 32,768 byte points, the default MPI jump shrinks from about **9.89–10.35×** to **1.75–1.79×**. Locality-aware Bruck's 16,368 → 16,384 byte jump shrinks from **2.85–2.91×** to **1.21–1.22×**.

![Four-node validation](figures-network-cliffs/cliffs.png)

## Mechanism supported by the source

The tagged [TCP component](https://github.com/open-mpi/ompi/blob/v2.1.1/opal/mca/btl/tcp/btl_tcp_component.c) initializes generic bandwidth and latency hints to 100 and allows per-interface overrides. It does not infer these interfaces' 40:1 physical link-speed difference in that initialization path. The [BML selection code](https://github.com/open-mpi/ompi/blob/v2.1.1/ompi/mca/bml/r2/bml_r2.c) constructs eager candidates using latency ranking and computes transport weights from bandwidth hints. [OB1's long-message selection](https://github.com/open-mpi/ompi/blob/v2.1.1/ompi/mca/pml/ob1/pml_ob1_rdma.c) constructs a separate RDMA-capable transport list, weights it, and advances its starting index. TCP emulates PUT, so this source-level use of an RDMA-capable list does not imply that native InfiniBand verbs are used.

The [send implementation](https://github.com/open-mpi/ompi/blob/v2.1.1/ompi/mca/pml/ob1/pml_ob1_sendreq.c) can start a contiguous long send through a zero-data rendezvous and follow with PUT/finish messages. The trace confirms extra control exchanges and connection changes. Together, the source, socket evidence, and interface controls explain why equal/default treatment of unequal networks can become particularly costly after the protocol transition. Exact per-message transport choices vary with progress and request state; these experiments do not reconstruct every choice in the original runs.

This also explains why the earlier interventions were insufficient: larger socket buffers and protocol-capability changes left both networks eligible. The earlier finding that the eager transition determines the cliff's position remains supported; the new finding identifies mixed-network selection as a major cause of its magnitude.

## Practical setting and remaining uncertainty

For this university cluster, the directly tested mitigation is:

```bash
mpirun --mca pml ob1 --mca btl self,vader,tcp \
  --mca btl_tcp_if_include ib0 ...
```

This keeps TCP and restricts its inter-node data transport to IPoIB. The interface name is specific to these hosts. Compare the unrestricted baseline and this setting explicitly when reporting measurements; the earlier saved figures were generated with unrestricted TCP and should not be silently relabeled as IPoIB-only.

A smaller residual long-message penalty remains, consistent with the additional rendezvous/control work observed in the trace. These experiments do not fully separate residual handshake cost, TCP backpressure, kernel acknowledgments, and MPI event dispatch. `strace` perturbs scheduling and timings; use its connection and syscall sequence as structural evidence, not its durations as an unbiased performance baseline. The old TCP progress-thread setting that previously crashed remains unsuitable as a workaround.

## Saved outputs and rerun

- [Progress timing log](36028.master.local.progress.log), [call timings](figures-progress/samples.csv), [resource records](figures-progress/resources.csv), [summaries](figures-progress/summary.csv).
- [Address-trace log](36032.master.local.trace.log), [eager trace](traces-progress/36032-65472.txt), [long-message trace](traces-progress/36032-65504.txt).
- [Network control log](36033.master.local.network.log), [summaries](figures-network/summary.csv).
- [Four-node validation log](36034.master.local.netcliffs.log), [summaries](figures-network-cliffs/summary.csv).

From the university checkout, submit `reproduction/progress.pbs`, `reproduction/network_progress.pbs`, or `reproduction/network_cliffs.pbs` with `qsub`. Run them sequentially to avoid overlapping experiments on these hosts. `trace_progress.pbs` runs only the short tracing phase. Compute nodes lack `strace`; first copy the login node's existing executable into `reproduction/runs/strace-tool` (the binary uses the cluster's existing libc/libgcc and installs nothing globally). The scripts invoke generated helper scripts through `bash` because the submission wrapper strips shebang lines, including those inside heredocs.

```bash
python reproduction/analyze_progress.py reproduction/36028.master.local.progress.log
python reproduction/analyze_progress.py --network --output reproduction/figures-network \
  reproduction/36033.master.local.network.log
python reproduction/analyze_cliffs.py --network --output reproduction/figures-network-cliffs \
  reproduction/36034.master.local.netcliffs.log
```

The analyzers require all expected controls, correctness markers, and complete timing grids. They reject duplicate timings. `analyze_progress.py` accepts independently complete timing controls even when the subsequent optional trace phase fails. Phase columns are separate maximum-rank values and must not be added to reconstruct a single rank's total. Repeated calls and passes within an allocation are not independent cluster allocations.
