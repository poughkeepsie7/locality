// Transport-only diagnostic: no application collectives in the timed region.
#include <mpi.h>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <ifaddrs.h>
#include <arpa/inet.h>
#include <numeric>
#include <random>
#include <sched.h>
#include <string>
#include <sys/resource.h>
#include <vector>

static void ck(int rc) { if (rc != MPI_SUCCESS) MPI_Abort(MPI_COMM_WORLD, rc); }
struct Case { int bytes, lanes, mode; };

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);
    int rank, size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    const bool trace = argc == 3;
    if ((!trace && argc != 2) || (size != 8 && size != 2)) MPI_Abort(MPI_COMM_WORLD, 1);
    const int ppn = size / 2, peer = (rank + ppn) % size;
    char hostname[MPI_MAX_PROCESSOR_NAME]; int len;
    MPI_Get_processor_name(hostname, &len);
    cpu_set_t cpus; CPU_ZERO(&cpus); sched_getaffinity(0, sizeof(cpus), &cpus);
    const int cpu = sched_getcpu();
    int socket = -1, core = -1;
    const std::string base = "/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/";
    std::ifstream(base + "physical_package_id") >> socket;
    std::ifstream(base + "core_id") >> core;
    std::printf("PLACE,%d,%s,%d,%d,%d,%d\n", rank, hostname, cpu, socket, core, CPU_COUNT(&cpus));
    if (rank % ppn == 0) {
        struct ifaddrs* interfaces = nullptr;
        if (getifaddrs(&interfaces) == 0) {
            for (auto p = interfaces; p; p = p->ifa_next) {
                if (!p->ifa_addr || p->ifa_addr->sa_family != AF_INET) continue;
                char address[INET_ADDRSTRLEN];
                inet_ntop(AF_INET, &reinterpret_cast<sockaddr_in*>(p->ifa_addr)->sin_addr,
                          address, sizeof(address));
                int speed = -1, mtu = -1;
                const std::string net = "/sys/class/net/" + std::string(p->ifa_name) + "/";
                // Virtual interfaces can return EINVAL when their speed is read.
                if (FILE* f = std::fopen((net + "speed").c_str(), "r")) {
                    if (std::fscanf(f, "%d", &speed) != 1) speed = -1;
                    std::fclose(f);
                }
                if (FILE* f = std::fopen((net + "mtu").c_str(), "r")) {
                    if (std::fscanf(f, "%d", &mtu) != 1) mtu = -1;
                    std::fclose(f);
                }
                std::printf("INTERFACE,%s,%s,%s,%d,%d\n", hostname, p->ifa_name, address, speed, mtu);
            }
            freeifaddrs(interfaces);
        }
    }
    std::vector<Case> cases;
    if (trace) cases.push_back({std::atoi(argv[2]), 1, 1});
    else {
        for (int bytes : {65472, 65504, 131008, 131040})
            for (int lanes : {1, ppn})
                for (int mode = 0; mode < 4; ++mode) cases.push_back({bytes, lanes, mode});
        std::mt19937 rng(std::atoi(argv[1]));
        std::shuffle(cases.begin(), cases.end(), rng);
    }
    const char* modes[] = {"sendfirst", "recvfirst", "pingpong", "oneway"};
    for (const auto c : cases) {
        const bool active = rank % ppn < c.lanes;
        const int count = c.bytes / sizeof(int);
        std::vector<int> input(count, rank), output(count, -1);
        auto exchange = [&](double* times) {
            const double t0 = MPI_Wtime();
            double t1 = t0, t2 = t0;
            if (active) {
                if (c.mode < 2) {
                    MPI_Request req[2];
                    if (c.mode == 0) {
                        ck(MPI_Isend(input.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD, &req[0]));
                        t1 = MPI_Wtime();
                        ck(MPI_Irecv(output.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD, &req[1]));
                    } else {
                        ck(MPI_Irecv(output.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD, &req[0]));
                        t1 = MPI_Wtime();
                        ck(MPI_Isend(input.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD, &req[1]));
                    }
                    t2 = MPI_Wtime();
                    ck(MPI_Waitall(2, req, MPI_STATUSES_IGNORE));
                } else if (c.mode == 2) {
                    if (rank < ppn) {
                        ck(MPI_Send(input.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD));
                        ck(MPI_Recv(output.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD, MPI_STATUS_IGNORE));
                    } else {
                        ck(MPI_Recv(output.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD, MPI_STATUS_IGNORE));
                        ck(MPI_Send(input.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD));
                    }
                } else {
                    if (rank < ppn) ck(MPI_Send(input.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD));
                    else ck(MPI_Recv(output.data(), count, MPI_INT, peer, 11, MPI_COMM_WORLD, MPI_STATUS_IGNORE));
                }
            }
            const double t3 = MPI_Wtime();
            if (times) {
                times[0] = t3 - t0;
                times[1] = t1 - t0;
                times[2] = t2 - t1;
                times[3] = t3 - t2;
            }
        };
        exchange(nullptr);
        if (active && (c.mode != 3 || rank >= ppn))
            for (int x : output) if (x != peer) MPI_Abort(MPI_COMM_WORLD, 3);
        const int iterations = trace ? 4 : 32;
        for (int batch = 0; batch < (trace ? 1 : 3); ++batch) {
            for (int i = 0; i < 8; ++i) exchange(nullptr);
            MPI_Barrier(MPI_COMM_WORLD);
            struct rusage before, after;
            getrusage(RUSAGE_SELF, &before);
            std::vector<double> times(iterations * 4), maximum(times.size());
            const double start = MPI_Wtime();
            for (int i = 0; i < iterations; ++i) {
                if (trace) { std::fprintf(stderr, "TRACE_BEGIN,%d,%d\n", rank, i); std::fflush(stderr); }
                exchange(times.data() + i * 4);
                if (trace) { std::fprintf(stderr, "TRACE_END,%d,%d\n", rank, i); std::fflush(stderr); }
            }
            const double elapsed = MPI_Wtime() - start;
            getrusage(RUSAGE_SELF, &after);
            if (active) {
                const double cpu_us = (after.ru_utime.tv_sec - before.ru_utime.tv_sec) * 1e6 +
                    after.ru_utime.tv_usec - before.ru_utime.tv_usec +
                    (after.ru_stime.tv_sec - before.ru_stime.tv_sec) * 1e6 +
                    after.ru_stime.tv_usec - before.ru_stime.tv_usec;
                std::printf("RESOURCE,%d,%d,%d,%s,%d,%.6f,%.3f,%ld,%ld\n", rank,
                    c.bytes, c.lanes, modes[c.mode], batch, elapsed * 1e6, cpu_us,
                    after.ru_nvcsw-before.ru_nvcsw, after.ru_nivcsw-before.ru_nivcsw);
            }
            MPI_Reduce(times.data(), maximum.data(), times.size(), MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
            if (!rank) for (int i = 0; i < iterations; ++i) {
                std::printf("PROGRESS,%d,%d,%s,%d,%d,%.6f,%.6f,%.6f,%.6f\n", c.bytes,
                    c.lanes, modes[c.mode], batch, i, maximum[4*i]*1e6,
                    maximum[4*i+1]*1e6, maximum[4*i+2]*1e6, maximum[4*i+3]*1e6);
            }
            std::fflush(stdout);
        }
        if (!rank) std::printf("CASE_DONE,%d,%d,%s\n", c.bytes, c.lanes, modes[c.mode]);
    }
    if (!rank) std::puts("PROGRESS_VERIFIED");
    MPI_Finalize();
}
