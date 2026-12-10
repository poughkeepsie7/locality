#include "uneven_allgather.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sched.h>
#include <string>
#include <vector>

namespace {

constexpr int nodes = 4;
constexpr int slots = 4;
constexpr int warmups = 25;
constexpr int iterations = 1000;
constexpr int batches = 7;
constexpr int payloads[] = {8, 1024, 16384};
const char *methods[] = {"Bruck", "Leader", "MPI"};
constexpr int method_count = sizeof(methods) / sizeof(methods[0]);

void check(int rc)
{
    if (rc == MPI_SUCCESS) return;
    char error[MPI_MAX_ERROR_STRING];
    int length;
    MPI_Error_string(rc, error, &length);
    std::fprintf(stderr, "MPI error: %.*s\n", length, error);
    MPI_Abort(MPI_COMM_WORLD, rc);
}

std::string cpu_binding()
{
    std::ifstream status("/proc/self/status");
    std::string line;
    const std::string field = "Cpus_allowed_list:";
    while (std::getline(status, line)) {
        if (line.compare(0, field.size(), field) == 0) {
            const auto start = line.find_first_not_of(" \t", field.size());
            if (start != std::string::npos) return line.substr(start);
        }
    }
    return "unknown";
}

void log_placement(MPI_Comm active, int rank, int size, int world_rank, int node,
        int local_slot, const char *layout, const int *expected)
{
    int actual[nodes] = {};
    actual[node] = 1;
    MPI_Allreduce(MPI_IN_PLACE, actual, nodes, MPI_INT, MPI_SUM, active);
    if (!std::equal(actual, actual + nodes, expected)) MPI_Abort(MPI_COMM_WORLD, 3);

    char hostname[MPI_MAX_PROCESSOR_NAME];
    int length;
    MPI_Get_processor_name(hostname, &length);
    const int cpu = sched_getcpu();
    const std::string binding = cpu_binding();
    if (cpu < 0 || binding == "unknown") MPI_Abort(MPI_COMM_WORLD, 4);
    constexpr int line_size = MPI_MAX_PROCESSOR_NAME + 512;
    char line[line_size] = {};
    const int written = std::snprintf(line, sizeof(line), "PLACEMENT,%s,%d,%d,%d,%d,%.*s,%d,\"%s\"",
            layout, rank, world_rank, node, local_slot, length, hostname, cpu, binding.c_str());
    if (written < 0 || written >= line_size) MPI_Abort(MPI_COMM_WORLD, 4);
    std::vector<char> lines(rank == 0 ? size * line_size : 0);
    MPI_Gather(line, line_size, MPI_CHAR, lines.data(), line_size, MPI_CHAR, 0, active);
    if (rank == 0) {
        std::printf("LAYOUT,%s,%d,%d+%d+%d+%d\n", layout, size,
                actual[0], actual[1], actual[2], actual[3]);
        for (int i = 0; i < size; ++i) std::puts(lines.data() + i * line_size);
        std::fflush(stdout);
    }
}

double slowest_seconds(double elapsed, MPI_Comm active)
{
    double slowest = 0.0;
    MPI_Reduce(&elapsed, &slowest, 1, MPI_DOUBLE, MPI_MAX, 0, active);
    return slowest;
}

void summarize(const char *layout, int bytes, const char *name, double *samples)
{
    std::sort(samples, samples + batches);
    // With seven batches, linearly interpolated quartiles fall at 1.5 and 4.5.
    std::printf("SUMMARY,%s,%d,%s,%.6f,%.6f,%.6f\n", layout, bytes, name,
            samples[3] * 1e6, (samples[1] + samples[2]) * 0.5e6,
            (samples[4] + samples[5]) * 0.5e6);
}

void measure_layout(MPI_Comm active, int world_rank, int node, int local_slot,
        const char *layout, const int *expected, bool timed)
{
    int rank, size;
    MPI_Comm_rank(active, &rank);
    MPI_Comm_size(active, &size);
    log_placement(active, rank, size, world_rank, node, local_slot, layout, expected);

    for (const int bytes : payloads) {
        const int count = bytes / sizeof(int);
        MPIX_Uneven_allgather *context = nullptr;
        double setup_samples[batches] = {};
        const int setup_attempts = timed ? batches : 1;
        for (int rep = 0; rep < setup_attempts; ++rep) {
            MPI_Barrier(active);
            const double start = MPI_Wtime();
            check(MPIX_Uneven_allgather_init(active, count, &context));
            const double elapsed = MPI_Wtime() - start;
            if (timed) {
                setup_samples[rep] = slowest_seconds(elapsed, active);
                if (rank == 0)
                    std::printf("BATCH,%s,%d,Setup,%d,%.6f\n", layout, bytes,
                            rep + 1, setup_samples[rep] * 1e6);
            }
            if (rep + 1 < setup_attempts) MPIX_Uneven_allgather_free(context);
        }

        std::vector<int> input(count), output(count * size), reference(output.size());
        for (int i = 0; i < count; ++i) input[i] = world_rank * count + i;
        const auto gather = [&](int method) {
            switch (method) {
                case 0: return MPIX_Uneven_allgather_bruck(context, input.data(), output.data());
                case 1: return MPIX_Uneven_allgather_leader(context, input.data(), output.data());
                default: return MPI_Allgather(input.data(), count, MPI_INT,
                        output.data(), count, MPI_INT, active);
            }
        };
        check(MPI_Allgather(input.data(), count, MPI_INT, reference.data(), count, MPI_INT, active));
        for (int method = 0; method < method_count - 1; ++method) {
            std::fill(output.begin(), output.end(), -1);
            check(gather(method));
            const auto mismatch = std::mismatch(output.begin(), output.end(), reference.begin());
            if (mismatch.first != output.end()) {
                std::fprintf(stderr, "%s %s %d B rank %d element %td: expected %d, got %d\n",
                        layout, methods[method], bytes, rank, mismatch.first - output.begin(),
                        *mismatch.second, *mismatch.first);
                MPI_Abort(MPI_COMM_WORLD, 5);
            }
        }
        MPI_Barrier(active);
        if (rank == 0) std::printf("VERIFIED,%s,%d\n", layout, bytes);

        if (timed) {
            double samples[method_count][batches] = {};
            for (int rep = 0; rep < batches; ++rep) {
                for (int offset = 0; offset < method_count; ++offset) {
                    const int method = (rep + offset) % method_count;
                    for (int i = 0; i < warmups; ++i) check(gather(method));
                    MPI_Barrier(active);
                    const double start = MPI_Wtime();
                    for (int i = 0; i < iterations; ++i) check(gather(method));
                    const double elapsed = (MPI_Wtime() - start) / iterations;
                    samples[method][rep] = slowest_seconds(elapsed, active);
                    if (rank == 0) {
                        std::printf("BATCH,%s,%d,%s,%d,%.6f\n", layout, bytes, methods[method],
                                rep + 1, samples[method][rep] * 1e6);
                        std::fflush(stdout);
                    }
                }
            }
            if (rank == 0) {
                summarize(layout, bytes, "Setup", setup_samples);
                for (int method = 0; method < method_count; ++method)
                    summarize(layout, bytes, methods[method], samples[method]);
            }
        }
        MPIX_Uneven_allgather_free(context);
    }
}

}  // namespace

int main(int argc, char **argv)
{
    static_assert(sizeof(int) == 4, "Expected four-byte integers");
    MPI_Init(&argc, &argv);
    int world_rank, world_size, local_slot, local_size;
    MPI_Comm_rank(MPI_COMM_WORLD, &world_rank);
    MPI_Comm_size(MPI_COMM_WORLD, &world_size);
    MPI_Comm local;
    MPI_Comm_split_type(MPI_COMM_WORLD, MPI_COMM_TYPE_SHARED, world_rank, MPI_INFO_NULL, &local);
    MPI_Comm_rank(local, &local_slot);
    MPI_Comm_size(local, &local_size);
    if (world_size != nodes * slots || local_size != slots) {
        if (local_slot == 0)
            std::fprintf(stderr, "Expected 16 ranks with four per node, got %d overall and %d here\n",
                    world_size, local_size);
        MPI_Abort(MPI_COMM_WORLD, 2);
    }
    int leader = world_rank;
    MPI_Bcast(&leader, 1, MPI_INT, 0, local);
    int leaders[nodes * slots];
    MPI_Allgather(&leader, 1, MPI_INT, leaders, 1, MPI_INT, MPI_COMM_WORLD);
    std::sort(leaders, leaders + world_size);
    const auto end = std::unique(leaders, leaders + world_size);
    const int node = std::find(leaders, end, leader) - leaders;
    MPI_Comm_free(&local);

    const struct {
        const char *name;
        int ranks[nodes];
        bool timed;
    } layouts[] = {
        {"4", {4, 0, 0, 0}, false},
        {"3+1", {3, 1, 0, 0}, false},
        {"4+2+3", {4, 2, 3, 0}, false},
        {"1+4+2+3", {1, 4, 2, 3}, false},
        {"3+3+3+3", {3, 3, 3, 3}, true},
        {"4+3+3+2", {4, 3, 3, 2}, true},
        {"4+4+2+2", {4, 4, 2, 2}, true},
        {"4+4+3+1", {4, 4, 3, 1}, true},
        {"2+2+2+2", {2, 2, 2, 2}, true},
        {"3+2+2+1", {3, 2, 2, 1}, true},
        {"3+3+1+1", {3, 3, 1, 1}, true},
        {"4+2+1+1", {4, 2, 1, 1}, true},
    };
    if (world_rank == 0) {
        std::printf("UNEVEN_CONFIG,%d,%d,%d\n", iterations, warmups, batches);
        std::puts("PLACEMENT_HEADER,layout,active_rank,world_rank,node,local_slot,host,current_cpu,allowed_cpus");
        std::puts("BATCH_HEADER,layout,bytes_per_rank,method,batch,slowest_us");
        std::puts("SUMMARY_HEADER,layout,bytes_per_rank,method,median_us,q1_us,q3_us");
    }
    for (const auto &layout : layouts) {
        MPI_Comm active;
        const int color = local_slot < layout.ranks[node] ? 0 : MPI_UNDEFINED;
        // Interleave nodes in correctness cases to test communicator-rank reordering.
        const int key = layout.timed ? world_rank : local_slot * nodes + nodes - 1 - node;
        MPI_Comm_split(MPI_COMM_WORLD, color, key, &active);
        if (active != MPI_COMM_NULL) {
            measure_layout(active, world_rank, node, local_slot, layout.name, layout.ranks, layout.timed);
            MPI_Comm_free(&active);
        }
        MPI_Barrier(MPI_COMM_WORLD);
    }
    MPI_Finalize();
    if (world_rank == 0) std::puts("UNEVEN_COMPLETE");
    return 0;
}
