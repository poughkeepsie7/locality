#ifndef MPI_ADVANCE_UNEVEN_ALLGATHER_H
#define MPI_ADVANCE_UNEVEN_ALLGATHER_H

#include <mpi.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct MPIX_Uneven_allgather MPIX_Uneven_allgather;

/* Create collectively on an intracommunicator spanning up to four nodes.
 * All ranks supply the same count of MPI_INT elements. The context owns
 * reusable buffers. Use distinct send and receive buffers, and make calls
 * in collective order without overlapping calls on the same context.
 */
int MPIX_Uneven_allgather_init(MPI_Comm comm, int count,
        MPIX_Uneven_allgather **context);
int MPIX_Uneven_allgather_bruck(MPIX_Uneven_allgather *context,
        const int *sendbuf, int *recvbuf);
int MPIX_Uneven_allgather_leader(MPIX_Uneven_allgather *context,
        const int *sendbuf, int *recvbuf);
void MPIX_Uneven_allgather_free(MPIX_Uneven_allgather *context);

#ifdef __cplusplus
}
#endif

#endif
