#include "mpi_advance.h"
#include <mpi.h>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sched.h>
#include <string>
#include <vector>

static void measure_payload(int payload_bytes, int rank, int size, int nodes, int ppn,
        bool single_socket, bool size_sweep, MPIX_Comm* topology)
{
    static_assert(sizeof(int) == 4, "Expected 4-byte integers");
    const int count = payload_bytes / sizeof(int);
    const int iterations = std::max(10, std::min(1000, (8 * 1024 * 1024) / payload_bytes));
    constexpr int repetitions = 7;
    std::vector<int> input(count);
    for (int i = 0; i < count; ++i)
        input[i] = rank * count + i;
    std::vector<int> output(count * size);
    const char* names[] = {"MPI", "Bruck", "Locality", "Hierarchical", "Multi-lane"};
    const auto gather = [&](int method) {
        switch (method) {
            case 0: return MPI_Allgather(input.data(), count, MPI_INT, output.data(), count, MPI_INT, MPI_COMM_WORLD);
            case 1: return allgather_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, MPI_COMM_WORLD);
            case 2: return allgather_loc_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, topology);
            case 3: return allgather_hier_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, topology);
            default: return allgather_mult_hier_bruck(input.data(), count, MPI_INT, output.data(), count, MPI_INT, topology);
        }
    };
    for (int method = 0; method < 5; ++method) {
        std::fill(output.begin(), output.end(), -1);
        gather(method);
        for (int i = 0; i < count * size; ++i) {
            if (output[i] != i) {
                std::fprintf(stderr, "%s at %d bytes: rank %d index %d expected %d, got %d\n",
                        names[method], payload_bytes, rank, i, i, output[i]);
                MPI_Abort(MPI_COMM_WORLD, 6);
            }
        }
    }
    for (int rep = 0; rep < repetitions; ++rep) {
        for (int offset = 0; offset < 5; ++offset) {
            const int method = (offset + rep) % 5;
            for (int i = 0; i < std::min(25, iterations); ++i) gather(method);
            MPI_Barrier(MPI_COMM_WORLD);
            const double start = MPI_Wtime();
            for (int i = 0; i < iterations; ++i) gather(method);
            const double elapsed = (MPI_Wtime() - start) / iterations;
            double slowest;
            MPI_Reduce(&elapsed, &slowest, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
            if (rank == 0) {
                if (size_sweep)
                    std::printf("SIZE_RESULT,%d,%d,%d,%s,%.12g\n",
                            payload_bytes, iterations, rep + 1, names[method], slowest);
                else
                    std::printf("RESULT,%d,%d,%d,%d,%s,%.12g\n",
                            nodes, ppn, single_socket, rep + 1, names[method], slowest);
                std::fflush(stdout);
            }
        }
    }
}

int main(int argc, char** argv)
{
    MPI_Init(&argc, &argv);
    int rank, size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    const bool size_sweep = argc == 5 && std::string(argv[4]) == "size_sweep";
    if (argc != 4 && !size_sweep) MPI_Abort(MPI_COMM_WORLD, 1);
    const int nodes = std::atoi(argv[1]);
    const int ppn = std::atoi(argv[2]);
    if (nodes < 1 || nodes > 4 || ppn < 2 || (ppn & (ppn - 1)) ||
            (nodes & (nodes - 1)) || size != nodes * ppn)
        MPI_Abort(MPI_COMM_WORLD, 2);

    if (size_sweep && (nodes != 4 || ppn != 4))
        MPI_Abort(MPI_COMM_WORLD, 2);

    MPIX_Comm* topology;
    MPIX_Comm_init(&topology, MPI_COMM_WORLD);
    MPIX_Comm_topo_init(topology);
    if (topology->ppn != ppn || topology->num_nodes != nodes ||
            topology->ordered_global_ranks[rank] != rank)
        MPI_Abort(MPI_COMM_WORLD, 3);

    const int cpu = sched_getcpu();
    const std::string cpu_path = "/sys/devices/system/cpu/cpu" +
            std::to_string(cpu) + "/topology/";
    int socket = -1, core = -1;
    std::ifstream(cpu_path + "physical_package_id") >> socket;
    std::ifstream(cpu_path + "core_id") >> core;
    const std::string placement_mode = argv[3];
    const bool smt = placement_mode == "smt" || placement_mode == "socket_smt";
    if (size_sweep && smt) MPI_Abort(MPI_COMM_WORLD, 7);
    const int placement[] = {socket, smt ? cpu : core};
    std::vector<int> placements(2 * size);
    MPI_Allgather(placement, 2, MPI_INT, placements.data(), 2, MPI_INT, MPI_COMM_WORLD);
    bool single_socket = true;
    for (int first = 0; first < size; first += ppn) {
        for (int i = first; i < first + ppn; ++i) {
            if (placements[2 * i] < 0 || placements[2 * i + 1] < 0)
                MPI_Abort(MPI_COMM_WORLD, 4);
            single_socket &= placements[2 * i] == placements[2 * first];
            for (int j = first; j < i; ++j)
                if (placements[2 * i] == placements[2 * j] &&
                        placements[2 * i + 1] == placements[2 * j + 1])
                    MPI_Abort(MPI_COMM_WORLD, 5);
        }
    }

    if ((size_sweep || placement_mode.compare(0, 7, "socket_") == 0) && !single_socket)
        MPI_Abort(MPI_COMM_WORLD, 7);

    if (size_sweep) {
        if (rank == 0) std::puts("SIZE_SWEEP,4,4");
        for (int bytes = 8; bytes <= (1 << 20); bytes *= 2) {
            measure_payload(bytes, rank, size, nodes, ppn, single_socket, size_sweep, topology);
            if (rank == 0) {
                std::printf("SIZE_VERIFIED,%d\n", bytes);
                std::fflush(stdout);
            }
        }
    } else {
        measure_payload(8, rank, size, nodes, ppn, single_socket, size_sweep, topology);
    }

    MPIX_Comm_free(&topology);
    MPI_Finalize();
    if (rank == 0) std::printf("VERIFIED,%d,%d\n", nodes, ppn);
    return 0;
}
