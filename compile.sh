#!/bin/bash
#PBS -N compile_bruck
#PBS -l nodes=1:ppn=4
#PBS -l walltime=00:10:00
#PBS -j oe

set -e
set -x

WORKDIR=/home/student4/BT2024135/locality
cd "$WORKDIR"
rm -f *.o build/bruck_allgather

module load mpi/openmpi-2.1.1

CFLAGS="-O3 -march=native -std=gnu99 -I src -I src/collective"

# 1. Collective routines
mpicc $CFLAGS -c src/collective/allgather.c -o allgather.o
mpicc $CFLAGS -c src/collective/gather.c   -o gather.o
mpicc $CFLAGS -c src/collective/bcast.c    -o bcast.o

# 2. Communicator module
for f in src/communicator/*.c; do
    [ -e "$f" ] || continue
    obj="$(basename "${f%.c}").o"
    mpicc $CFLAGS -c "$f" -o "$obj"
done

# 3. Utils sources
for f in src/utils/*.c; do
    [ -e "$f" ] || continue
    obj="$(basename "${f%.c}").o"
    mpicc $CFLAGS -c "$f" -o "$obj"
done

# 4. C++ benchmark driver
mpic++ -O3 -march=native -std=c++11 -I src -I src/collective \
       -c benchmarks/bruck_allgather.cpp -o bruck_allgather.o

# 5. Link
mpic++ *.o -o build/bruck_allgather

echo "Compilation finished OK on $(date)"
ls -l build/bruck_allgather
