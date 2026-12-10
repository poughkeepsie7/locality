#include "uneven_allgather.h"

#include <limits.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { MAX_NODES = 4, RADIX = 3, MAX_ROUNDS = 2 };

struct node_block
{
    int first_member;
    int members;
    int count;
    int displacement;
};

struct exchange
{
    int send_peer, recv_peer;
    int send_count, recv_count, recv_offset;
    int owner;
};

struct bruck_round
{
    struct exchange exchanges[RADIX - 1];
    int num_exchanges;
    int *counts, *displacements;
};

struct MPIX_Uneven_allgather
{
    MPI_Comm exchange_comm, local_comm, leaders;
    int rank, size, local_rank, local_size, node, num_nodes, count, total;
    struct node_block nodes[MAX_NODES];
    int *members;
    int *scratch;
    int *local_layouts;
    int leader_counts[MAX_NODES], leader_displacements[MAX_NODES];
    int rotated_offsets[MAX_NODES + 1];
    struct bruck_round rounds[MAX_ROUNDS];
    int num_rounds;
};

static int next_node(int node, int distance, int num_nodes)
{
    return (node + distance + num_nodes) % num_nodes;
}

static void plan_rounds(MPIX_Uneven_allgather *ctx)
{
    int exchange_index = 0;
    for (int stride = 1; stride < ctx->num_nodes; stride *= RADIX)
    {
        struct bruck_round *round = &ctx->rounds[ctx->num_rounds];
        round->counts = ctx->local_layouts + (2 * ctx->num_rounds) * (size_t)ctx->local_size;
        round->displacements = round->counts + ctx->local_size;
        ++ctx->num_rounds;

        for (int lane = 1; lane < RADIX && lane * stride < ctx->num_nodes; ++lane)
        {
            const int distance = lane * stride;
            const int remaining = ctx->num_nodes - distance;
            const int blocks = remaining < stride ? remaining : stride;
            const struct node_block *source = &ctx->nodes[next_node(ctx->node, distance, ctx->num_nodes)];
            const struct node_block *target = &ctx->nodes[next_node(ctx->node, -distance, ctx->num_nodes)];
            struct exchange *step = &round->exchanges[round->num_exchanges++];
            // Each endpoint selects the same exchange index in its own member list.
            step->owner = exchange_index % ctx->local_size;
            step->recv_peer = ctx->members[source->first_member + exchange_index % source->members];
            step->send_peer = ctx->members[target->first_member + exchange_index % target->members];
            step->send_count = ctx->rotated_offsets[blocks];
            step->recv_offset = ctx->rotated_offsets[distance];
            step->recv_count = ctx->rotated_offsets[distance + blocks] - step->recv_offset;
            // There are at most two adjacent receive blocks per round. Only a
            // single-rank node can assign both to the same owner.
            if (round->counts[step->owner] == 0)
                round->displacements[step->owner] = step->recv_offset;
            round->counts[step->owner] += step->recv_count;
            ++exchange_index;
        }
    }
}

static int discover_nodes(MPIX_Uneven_allgather *ctx, MPI_Comm comm, int *rank_leaders)
{
    int root = ctx->rank;
    int rc = MPI_Bcast(&root, 1, MPI_INT, 0, ctx->local_comm);
    if (rc != MPI_SUCCESS) return rc;
    rc = MPI_Allgather(&root, 1, MPI_INT, rank_leaders, 1, MPI_INT, comm);
    if (rc != MPI_SUCCESS) return rc;

    // The smallest communicator rank on each node both identifies the node
    // and determines its position in the leaders' communicator.
    int member = 0;
    for (int leader = 0; leader < ctx->size; ++leader)
    {
        if (rank_leaders[leader] != leader) continue;
        if (ctx->num_nodes == MAX_NODES) return MPI_ERR_DIMS;
        const int node = ctx->num_nodes++;
        if (root == leader) ctx->node = node;
        struct node_block *block = &ctx->nodes[node];
        block->first_member = member;
        block->displacement = member * ctx->count;
        for (int rank = leader; rank < ctx->size; ++rank)
            if (rank_leaders[rank] == leader) ctx->members[member++] = rank;
        block->members = member - block->first_member;
        block->count = block->members * ctx->count;
        ctx->leader_counts[node] = block->count;
        ctx->leader_displacements[node] = block->displacement;
    }
    for (int i = 0; i < ctx->num_nodes; ++i)
    {
        const int node = next_node(ctx->node, i, ctx->num_nodes);
        ctx->rotated_offsets[i + 1] = ctx->rotated_offsets[i] + ctx->nodes[node].count;
    }
    plan_rounds(ctx);
    return MPI_SUCCESS;
}

static int configure(MPIX_Uneven_allgather *ctx, MPI_Comm comm, int *rank_leaders)
{
    int rc = MPI_Comm_split_type(comm, MPI_COMM_TYPE_SHARED, ctx->rank,
            MPI_INFO_NULL, &ctx->local_comm);
    if (rc != MPI_SUCCESS) return rc;
    MPI_Comm_rank(ctx->local_comm, &ctx->local_rank);
    MPI_Comm_size(ctx->local_comm, &ctx->local_size);

    ctx->local_layouts = (int *)calloc(2 * MAX_ROUNDS * (size_t)ctx->local_size, sizeof(int));
    int allocated = ctx->local_layouts != NULL;
    rc = MPI_Allreduce(MPI_IN_PLACE, &allocated, 1, MPI_INT, MPI_MIN, comm);
    if (rc != MPI_SUCCESS) return rc;
    if (!allocated) return MPI_ERR_NO_MEM;

    rc = discover_nodes(ctx, comm, rank_leaders);
    if (rc != MPI_SUCCESS) return rc;
    rc = MPI_Comm_split(comm, ctx->local_rank == 0 ? 0 : MPI_UNDEFINED,
            ctx->node, &ctx->leaders);
    if (rc != MPI_SUCCESS) return rc;
    // Private message context for the point-to-point rounds.
    return MPI_Comm_dup(comm, &ctx->exchange_comm);
}

int MPIX_Uneven_allgather_init(MPI_Comm comm, int count, MPIX_Uneven_allgather **context)
{
    int size, inter;
    *context = NULL;
    MPI_Comm_test_inter(comm, &inter);
    if (inter) return MPI_ERR_COMM;
    MPI_Comm_size(comm, &size);
    if (count < 0 || count > INT_MAX / size) return MPI_ERR_COUNT;
    const int total = size * count;
    if ((size_t)total > SIZE_MAX / sizeof(int) ||
            (size_t)size > SIZE_MAX / sizeof(int) / (2 * MAX_ROUNDS))
        return MPI_ERR_COUNT;

    MPIX_Uneven_allgather *ctx = (MPIX_Uneven_allgather *)calloc(1, sizeof(*ctx));
    int *rank_leaders = (int *)malloc((size_t)size * sizeof(int));
    if (ctx)
    {
        ctx->exchange_comm = MPI_COMM_NULL;
        ctx->local_comm = MPI_COMM_NULL;
        ctx->leaders = MPI_COMM_NULL;
        ctx->size = size;
        ctx->count = count;
        ctx->total = total;
        MPI_Comm_rank(comm, &ctx->rank);
        ctx->members = (int *)malloc((size_t)size * sizeof(int));
        if (total) ctx->scratch = (int *)malloc((size_t)total * sizeof(int));
    }
    int allocated = ctx && rank_leaders && ctx->members && (total == 0 || ctx->scratch);
    int rc = MPI_Allreduce(MPI_IN_PLACE, &allocated, 1, MPI_INT, MPI_MIN, comm);
    if (rc == MPI_SUCCESS)
        rc = allocated ? configure(ctx, comm, rank_leaders) : MPI_ERR_NO_MEM;
    free(rank_leaders);
    if (rc == MPI_SUCCESS)
        *context = ctx;
    else
        MPIX_Uneven_allgather_free(ctx);
    return rc;
}

void MPIX_Uneven_allgather_free(MPIX_Uneven_allgather *ctx)
{
    if (!ctx) return;
    if (ctx->leaders != MPI_COMM_NULL) MPI_Comm_free(&ctx->leaders);
    if (ctx->local_comm != MPI_COMM_NULL) MPI_Comm_free(&ctx->local_comm);
    if (ctx->exchange_comm != MPI_COMM_NULL) MPI_Comm_free(&ctx->exchange_comm);
    free(ctx->local_layouts);
    free(ctx->scratch);
    free(ctx->members);
    free(ctx);
}

static void restore_rank_order(MPIX_Uneven_allgather *ctx, int *recvbuf, int first_node)
{
    const int *block_data = ctx->scratch;
    for (int i = 0; i < ctx->num_nodes; ++i)
    {
        const struct node_block *block = &ctx->nodes[next_node(first_node, i, ctx->num_nodes)];
        for (int j = 0; j < block->members; ++j)
        {
            const int member = ctx->members[block->first_member + j];
            memcpy(recvbuf + member * ctx->count, block_data, (size_t)ctx->count * sizeof(int));
            block_data += ctx->count;
        }
    }
}

int MPIX_Uneven_allgather_bruck(MPIX_Uneven_allgather *ctx, const int *sendbuf, int *recvbuf)
{
    if (ctx->count == 0) return MPI_SUCCESS;
    int rc = MPI_Allgather(sendbuf, ctx->count, MPI_INT, ctx->scratch,
            ctx->count, MPI_INT, ctx->local_comm);
    if (rc != MPI_SUCCESS) return rc;

    // Before a round, every local rank has the same cyclic prefix of node
    // blocks. Each lane forwards part or all of that prefix and appends its
    // received blocks directly in the slots used by the local allgatherv.
    for (int i = 0; i < ctx->num_rounds; ++i)
    {
        const struct bruck_round *round = &ctx->rounds[i];
        MPI_Request requests[2 * (RADIX - 1)];
        int used = 0;
        for (int j = 0; j < round->num_exchanges; ++j)
        {
            const struct exchange *step = &round->exchanges[j];
            if (step->owner != ctx->local_rank) continue;
            rc = MPI_Irecv(ctx->scratch + step->recv_offset, step->recv_count,
                    MPI_INT, step->recv_peer, i, ctx->exchange_comm, &requests[used]);
            if (rc != MPI_SUCCESS) break;
            ++used;
        }
        for (int j = 0; rc == MPI_SUCCESS && j < round->num_exchanges; ++j)
        {
            const struct exchange *step = &round->exchanges[j];
            if (step->owner != ctx->local_rank) continue;
            rc = MPI_Isend(ctx->scratch, step->send_count, MPI_INT, step->send_peer,
                    i, ctx->exchange_comm, &requests[used]);
            if (rc == MPI_SUCCESS) ++used;
        }
        if (rc != MPI_SUCCESS)
        {
            for (int j = 0; j < used; ++j) MPI_Cancel(&requests[j]);
            MPI_Waitall(used, requests, MPI_STATUSES_IGNORE);
            return rc;
        }
        rc = MPI_Waitall(used, requests, MPI_STATUSES_IGNORE);
        if (rc != MPI_SUCCESS) return rc;
        rc = MPI_Allgatherv(MPI_IN_PLACE, 0, MPI_INT, ctx->scratch, round->counts,
                round->displacements, MPI_INT, ctx->local_comm);
        if (rc != MPI_SUCCESS) return rc;
    }
    restore_rank_order(ctx, recvbuf, ctx->node);
    return MPI_SUCCESS;
}

int MPIX_Uneven_allgather_leader(MPIX_Uneven_allgather *ctx, const int *sendbuf, int *recvbuf)
{
    if (ctx->count == 0) return MPI_SUCCESS;
    int rc = MPI_Gather(sendbuf, ctx->count, MPI_INT,
            ctx->scratch + ctx->nodes[ctx->node].displacement, ctx->count, MPI_INT,
            0, ctx->local_comm);
    if (rc != MPI_SUCCESS) return rc;
    if (ctx->local_rank == 0)
    {
        rc = MPI_Allgatherv(MPI_IN_PLACE, 0, MPI_INT, ctx->scratch, ctx->leader_counts,
                ctx->leader_displacements, MPI_INT, ctx->leaders);
        if (rc != MPI_SUCCESS) return rc;
    }
    rc = MPI_Bcast(ctx->scratch, ctx->total, MPI_INT, 0, ctx->local_comm);
    if (rc != MPI_SUCCESS) return rc;
    restore_rank_order(ctx, recvbuf, 0);
    return MPI_SUCCESS;
}
