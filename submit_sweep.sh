#!/bin/bash
# submit_sweep.sh — run from login node as student4
# Submits one PBS job per (4 nodes fixed, varying PPN) configuration.
# Nodes are pinned to compute00..compute03 — the whitelist from ssh_all.sh
# (all rc=0). compute07 is excluded because it refuses passwordless SSH
# from student3 and hangs mpirun.

cd /home/student4/BT2024135/locality
mkdir -p logs && chmod 777 logs

for PPN in 2 4 8 16 20; do
    TOTAL=$((4 * PPN))

    # Explicit 4-node allocation, each node with PPN slots.
    # `${PPN}` is expanded here (outer script), so the .pbs file will
    # contain the literal numbers, e.g. `compute00:ppn=4+compute01:ppn=4+...`
    NODES_SPEC="compute00:ppn=${PPN}+compute01:ppn=${PPN}+compute02:ppn=${PPN}+compute03:ppn=${PPN}"

    JOB="job_${PPN}ppn.sh"

    cat > "$JOB" <<EOF
#!/bin/bash
#PBS -N bruck_${PPN}ppn
#PBS -l nodes=${NODES_SPEC}
#PBS -l walltime=00:05:00
#PBS -j oe

LOG=/home/student4/BT2024135/locality/logs/run.4n_${PPN}p.\${PBS_JOBID}.log
exec > "\$LOG" 2>&1

echo "=== config nodes=4 ppn=${PPN} total=${TOTAL} \$(date) ==="
echo "--- nodefile ---"
cat "\$PBS_NODEFILE"
echo "---"

cd /home/student4/BT2024135/locality || exit 2
module purge
module load mpi/openmpi-2.1.1

timeout --signal=KILL 90 \\
    mpirun --prefix /opt/apps/mpi/openmpi-2.1.1 \\
       -x LD_LIBRARY_PATH \\
       --mca plm_rsh_agent /bin/ssh \\
       --mca orte_base_help_aggregate 0 \\
       --hostfile "\$PBS_NODEFILE" \\
       -np ${TOTAL} \\
       ./build/bruck_allgather
echo "=== mpirun rc=\$? \$(date) ==="
EOF

    chmod +x "$JOB"
    echo "Submitting PPN=${PPN} (total=${TOTAL}) -> ${JOB}"
    qsub "$JOB"
done
