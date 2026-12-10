#!/bin/bash
set -e
if ! command -v qsub >/dev/null 2>&1; then
    echo 'Run this script on the university login node after: ssh student4@172.16.201.12' >&2
    exit 2
fi
cd /home/student4/BT2024135/locality
mkdir -p reproduction/runs
setfacl -m u:student3:rwx reproduction/runs
four_nodes=compute01:ppn=4+compute02:ppn=4+compute04:ppn=4+compute06:ppn=4
for shape in "$@"; do
case "$shape" in
4size) nodes=4; ppns=4; spec=$four_nodes;;
*) echo "Unknown configuration: $shape" >&2; exit 2;;
esac
file="reproduction/job_$shape.pbs"
printf '#!/bin/bash\n#PBS -N bt135_%s\n#PBS -l nodes=%s\n#PBS -l walltime=00:12:00\n#PBS -j oe\n#PBS -o /home/student4/BT2024135/locality/reproduction/\nexport SWEEP_NODES=%s\nexport SWEEP_PPN="%s"\n' "$shape" "$spec" "$nodes" "$ppns" > "$file"
if [[ "$shape" = 4size ]]; then
    printf 'export SIZE_SWEEP=1\n' >> "$file"
fi
printf 'exec bash /home/student4/BT2024135/locality/reproduction/measure.pbs\n' >> "$file"
qsub "$file" || exit
done
