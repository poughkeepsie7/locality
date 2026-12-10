// Diagnostic harness: reuse placement/correctness helpers, leave the extension unchanged.
#define main uneven_reference_main
#include "measure_uneven.cpp"
#undef main
#include <random>
#include <numeric>

namespace {
constexpr int diag_iterations = 32;
constexpr int diag_batches = 3;
constexpr int diag_warmups = 5;
const int diag_payloads[] = {1024, 8192, 12288, 15360, 16320, 16352, 16368,
    16376, 16380, 16384, 16388, 16400, 16448, 17408, 21824, 21840, 21844,
    21848, 24576, 32752, 32768, 32784, 34816};
const int diag_layouts[][4] = {{2,2,2,2}, {3,2,2,1}, {3,3,1,1}, {4,2,1,1},
    {3,3,3,3}, {4,3,3,2}, {4,4,2,2}, {4,4,3,1}};
}

int main(int argc, char **argv)
{
    MPI_Init(&argc, &argv);
    int rank, size, slot, local_size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    if (argc != 3) MPI_Abort(MPI_COMM_WORLD, 10);
    const int pass = std::atoi(argv[1]);
    const std::string control = argv[2];
    if ((pass != 1 && pass != 2) || (control != "auto64" && control != "ib064" &&
            control != "auto128" && control != "ib0128")) MPI_Abort(MPI_COMM_WORLD, 10);
    MPI_Comm local;
    check(MPI_Comm_split_type(MPI_COMM_WORLD, MPI_COMM_TYPE_SHARED, rank, MPI_INFO_NULL, &local));
    MPI_Comm_rank(local, &slot);
    MPI_Comm_size(local, &local_size);
    if (size != 16 || local_size != 4) MPI_Abort(MPI_COMM_WORLD, 11);
    int leader = rank;
    check(MPI_Bcast(&leader, 1, MPI_INT, 0, local));
    int all_leaders[16];
    check(MPI_Allgather(&leader, 1, MPI_INT, all_leaders, 1, MPI_INT, MPI_COMM_WORLD));
    std::sort(all_leaders, all_leaders + size);
    const auto last = std::unique(all_leaders, all_leaders + size);
    if (last - all_leaders != 4) MPI_Abort(MPI_COMM_WORLD, 11);
    const int node = std::find(all_leaders, last, leader) - all_leaders;
    MPI_Comm_free(&local);
    std::mt19937 rng(8173 + pass);
    std::vector<int> order(8);
    std::iota(order.begin(), order.end(), 0);
    std::shuffle(order.begin(), order.end(), rng);
    if (rank == 0) {
        std::printf("DIAG_BEGIN,%d,%s,%d,%d,%d,%d\n", pass, control.c_str(),
                diag_iterations, diag_warmups, diag_batches, 8173 + pass);
        for (const char *key : {"OMPI_MCA_btl_tcp_if_include", "OMPI_MCA_btl_tcp_if_exclude",
                "OMPI_MCA_btl_tcp_eager_limit", "OMPI_MCA_btl_tcp_rndv_eager_limit", "OMPI_MCA_pml"}) {
            const char *value = std::getenv(key);
            std::printf("MCA,%s,%s\n", key, value ? value : "<unset>");
        }
    }
    for (int index : order) {
        const int *layout = diag_layouts[index];
        const std::string name = std::to_string(layout[0]) + "+" + std::to_string(layout[1]) +
            "+" + std::to_string(layout[2]) + "+" + std::to_string(layout[3]);
        MPI_Comm active;
        check(MPI_Comm_split(MPI_COMM_WORLD, slot < layout[node] ? 0 : MPI_UNDEFINED, rank, &active));
        std::vector<int> payload_order(std::begin(diag_payloads), std::end(diag_payloads));
        std::shuffle(payload_order.begin(), payload_order.end(), rng);
        if (active != MPI_COMM_NULL) {
            int active_rank, active_size;
            MPI_Comm_rank(active, &active_rank);
            MPI_Comm_size(active, &active_size);
            log_placement(active, active_rank, active_size, rank, node, slot, name.c_str(), layout);
            for (int bytes : payload_order) {
                const int count = bytes / sizeof(int);
                MPIX_Uneven_allgather *ctx = nullptr;
                check(MPIX_Uneven_allgather_init(active, count, &ctx));
                std::vector<int> input(count), output(count * active_size), reference(output.size());
                for (int i = 0; i < count; ++i) input[i] = rank * count + i;
                check(MPI_Allgather(input.data(), count, MPI_INT, reference.data(), count, MPI_INT, active));
                const auto call = [&](int method) {
                    if (method == 0) return MPIX_Uneven_allgather_bruck(ctx, input.data(), output.data());
                    if (method == 1) return MPIX_Uneven_allgather_leader(ctx, input.data(), output.data());
                    return MPI_Allgather(input.data(), count, MPI_INT, output.data(), count, MPI_INT, active);
                };
                for (int method = 0; method < 3; ++method) {
                    std::fill(output.begin(), output.end(), -1);
                    check(call(method));
                    if (output != reference) MPI_Abort(MPI_COMM_WORLD, 12);
                }
                if (active_rank == 0) {
                    std::printf("DIAG_VERIFIED,%d,%s,%s,%d\n", pass, control.c_str(), name.c_str(), bytes);
                    for (int n = 0; n < 4; ++n)
                        std::printf("NODE_BLOCK,%d,%s,%s,%d,%d,%d\n", pass, control.c_str(),
                                name.c_str(), bytes, n, layout[n] * bytes);
                }
                for (int batch = 1; batch <= diag_batches; ++batch) {
                    for (int offset = 0; offset < 3; ++offset) {
                        const int method = (batch - 1 + offset) % 3;
                        for (int w = 0; w < diag_warmups; ++w) check(call(method));
                        check(MPI_Barrier(active));
                        const double start = MPI_Wtime();
                        for (int it = 0; it < diag_iterations; ++it) check(call(method));
                        const double maximum = slowest_seconds((MPI_Wtime() - start) / diag_iterations, active);
                        if (active_rank == 0)
                            std::printf("DIAG_BATCH,%d,%s,%s,%d,%s,%d,%.9f\n", pass, control.c_str(),
                                    name.c_str(), bytes, methods[method], batch, maximum * 1e6);
                    }
                }
                MPIX_Uneven_allgather_free(ctx);
                if (active_rank == 0) std::fflush(stdout);
            }
            MPI_Comm_free(&active);
        }
        check(MPI_Barrier(MPI_COMM_WORLD));
    }
    if (rank == 0) std::printf("DIAG_COMPLETE,%d,%s\n", pass, control.c_str());
    MPI_Finalize();
    return 0;
}
