# Locality-aware Allgather prompts

## Codex

- Extend the locality-aware Bruck Allgather to support different numbers of MPI ranks per node on our existing four-node PBS cluster. Discover node membership once, use radix-3 exchanges over node IDs, distribute exchanges across each node's actual local ranks, and redistribute received blocks locally with MPI_Allgatherv. Restore communicator-rank order in the final output. Initially support equal per-rank counts and contiguous MPI_INT buffers. Add a single-leader baseline, compare every output element against MPI_Allgather, and measure setup separately from collective latency.

- Extend the evaluation with repeated allocations and more uneven layouts so that the final comparison has stronger experimental support.

- Why does the message-size experiment use one pilot job, while the final results use three allocation runs? Explain the purpose of each stage.

- Show the new plots comparing automatic TCP interface selection with TCP restricted to ib0. Interpret what the differences mean for both the reproduction and the uneven-rank extension.

- Check whether the repository includes the steps needed to reproduce both experiments and the tests claimed in the report. Add the missing instructions.

- Keep the commands for the original reproduction and the uneven-rank extension separate.

- In MPIX_Uneven_allgather_bruck, show the code for the initial local Allgather, inter-node exchange loops, local MPI_Allgatherv, and restore_rank_order so that each stage can be explained during the project demonstration.
