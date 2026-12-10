// Focused diagnostics; leaves the original reproduction benchmark unchanged.
#include "mpi_advance.h"
#include <mpi.h>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

static void check(int rc) {
    if (rc != MPI_SUCCESS) MPI_Abort(MPI_COMM_WORLD, rc);
}

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);
    int rank, size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    if (argc != 2 || size != 16) MPI_Abort(MPI_COMM_WORLD, 1);
    const bool exchange = std::string(argv[1]) == "exchange";
    if (!exchange && std::string(argv[1]) != "collective") MPI_Abort(MPI_COMM_WORLD, 1);
    MPIX_Comm* topo;
    MPIX_Comm_init(&topo, MPI_COMM_WORLD);
    MPIX_Comm_topo_init(topo);
    if (topo->ppn != 4 || topo->num_nodes != 4 ||
            topo->ordered_global_ranks[rank] != rank) MPI_Abort(MPI_COMM_WORLD, 2);
    char host[MPI_MAX_PROCESSOR_NAME];
    int hostlen;
    MPI_Get_processor_name(host, &hostlen);
    std::printf("PLACEMENT,%d,%s\n", rank, host);
    // Dense brackets around the suspected 8B/4B/2B aggregation crossings.
    const std::vector<int> collective_sizes = {
        3072, 3124, 3128, 4096, 7680, 8176, 8192, 8704,
        15360, 16352, 16368, 16384, 17408,
        30720, 32736, 32768, 34816, 61440, 65504, 65536, 69632};
    const std::vector<int> exchange_sizes = {
        61440, 65408, 65472, 65504, 65520, 65536, 65552, 69632,
        122880, 130944, 131008, 131040, 131056, 131072, 139264};
    const auto& sizes = exchange ? exchange_sizes : collective_sizes;
    const char* names[] = {"MPI", "Bruck", "Locality", "Hierarchical", "Multi-lane"};
    const int iterations = 24;
    for (int bytes : sizes) {
        const int count = bytes / sizeof(int);
        std::vector<int> input(count), output(count * size);
        for (int i = 0; i < count; ++i) input[i] = rank * count + i;
        for (int method = 0; method < (exchange ? 4 : 5); ++method) {
            // 1 or 4 simultaneous inter-node lanes, send-first or receive-first.
            const int lanes = method < 2 ? 1 : 4;
            const bool receive_first = method % 2;
            const int peer = rank ^ 4;
            auto call = [&]() {
                if (exchange) {
                    if (rank % 4 < lanes) {
                        MPI_Request req[2];
                        if (receive_first) {
                            check(MPI_Irecv(output.data(), count, MPI_INT, peer, 17, MPI_COMM_WORLD, &req[0]));
                            check(MPI_Isend(input.data(), count, MPI_INT, peer, 17, MPI_COMM_WORLD, &req[1]));
                        } else {
                            check(MPI_Isend(input.data(), count, MPI_INT, peer, 17, MPI_COMM_WORLD, &req[0]));
                            check(MPI_Irecv(output.data(), count, MPI_INT, peer, 17, MPI_COMM_WORLD, &req[1]));
                        }
                        check(MPI_Waitall(2, req, MPI_STATUSES_IGNORE));
                    }
                } else {
                    switch (method) {
                    case 0: check(MPI_Allgather(input.data(), count, MPI_INT, output.data(), count, MPI_INT, MPI_COMM_WORLD)); break;
                    case 1: allgather_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, MPI_COMM_WORLD); break;
                    case 2: allgather_loc_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, topo); break;
                    case 3: allgather_hier_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, topo); break;
                    case 4: allgather_mult_hier_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, topo); break;
                    }
                }
            };
            std::fill(output.begin(), output.end(), -1);
            call();
            const int verify_count = exchange ? (rank % 4 < lanes ? count : 0) : count * size;
            for (int i = 0; i < verify_count; ++i) {
                const int expected = exchange ? peer * count + i : i;
                if (output[i] != expected) MPI_Abort(MPI_COMM_WORLD, 3);
            }
            for (int batch = 0; batch < 3; ++batch) {
                for (int i = 0; i < 5; ++i) call();
                MPI_Barrier(MPI_COMM_WORLD);
                const double start = MPI_Wtime();
                for (int i = 0; i < iterations; ++i) call();
                const double elapsed = (MPI_Wtime() - start) / iterations;
                double maximum;
                MPI_Reduce(&elapsed, &maximum, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
                if (!rank) {
                    std::printf("CLIFF,%s,%d,%d,%d,%d,%s,%.12g\n", argv[1], bytes,
                        batch, exchange ? lanes : 0, exchange ? receive_first : 0,
                        exchange ? "Exchange" : names[method], maximum);
                    std::fflush(stdout);
                }
            }
        }
    }
    MPIX_Comm_free(&topo);
    if (!rank) std::printf("CLIFF_VERIFIED,%s\n", argv[1]);
    MPI_Finalize();
}
