#!/usr/bin/env python3
"""Compare historical automatic-TCP and ib0-only uneven-extension allocations."""
import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median
from plot_common import np, plt, save, write_csv
from plot_uneven import read_job, read_transport


def collect(paths, interface):
    if len({p.stem for p in paths}) != len(paths):
        raise ValueError('Each allocation must be supplied once')
    values, jobs = defaultdict(list), defaultdict(list)
    metadata, reference = [], None
    for path in paths:
        samples, layouts, config, hosts, exclusive, hashes = read_job(path)
        transport, recorded = read_transport(path)
        if transport != ('tcp',interface,'65536','65536','ob1'):
            raise ValueError(f'{path}: unexpected transport {transport}')
        if interface == 'ib0' and not recorded:
            raise ValueError('ib0 jobs must explicitly record their transport')
        if not exclusive:
            raise ValueError(f'{path}: expected exclusive allocation')
        # Launcher hashes differ because interface selection is the intervention.
        source = tuple(hashes.get(k) for k in ('measure_uneven.cpp','uneven_allgather.c'))
        if not all(source):
            raise ValueError('Missing benchmark or collective source hash')
        timed = tuple(sorted({k[0] for k in samples}))
        signature = (timed,config,hosts,source)
        if reference is not None and signature != reference:
            raise ValueError('Layouts, settings, hosts, or implementation/driver hashes differ')
        reference = signature
        for (layout,payload,method,batch), us in samples.items():
            values[layout,payload,method].append(us)
            jobs[path.stem,layout,payload,method].append(us)
        metadata.append((path.stem,interface,exclusive,*source))
    return values,jobs,metadata,reference


def compare(baseline_paths, ib0_paths, output):
    if {p.stem for p in baseline_paths} & {p.stem for p in ib0_paths}:
        raise ValueError('A job cannot appear in both cohorts')
    before,before_jobs,before_meta,before_sig = collect(baseline_paths,'auto')
    after,after_jobs,after_meta,after_sig = collect(ib0_paths,'ib0')
    if before_sig != after_sig:
        raise ValueError('Cohorts differ in more than transport/launcher')
    output.mkdir(parents=True,exist_ok=True)
    summary = []
    for key in sorted(before):
        a,b = before[key],after[key]
        am,bm = median(a),median(b)
        summary.append((*key,len(baseline_paths),len(ib0_paths),am,bm,am/bm,
                        *np.percentile(a,(25,75)),*np.percentile(b,(25,75))))
    write_csv(output/'comparison.csv',
              ('layout','bytes_per_rank','method','baseline_jobs','ib0_jobs',
               'baseline_median_us','ib0_median_us','ratio_of_pooled_medians',
               'baseline_p25_us','baseline_p75_us','ib0_p25_us','ib0_p75_us'),summary)
    write_csv(output/'jobs.csv',('job','interface','exclusive','driver_sha256','collective_sha256'),before_meta+after_meta)
    per_job = []
    for interface,group in (('auto',before_jobs),('ib0',after_jobs)):
        per_job.extend((interface,*key,median(v)) for key,v in sorted(group.items()))
    write_csv(output/'per_job.csv',('interface','job','layout','bytes_per_rank','method','median_us'),per_job)
    layouts = sorted({k[0] for k in before}, key=lambda l:(sum(map(int,l.split('+'))),l))
    x = np.arange(len(layouts))
    fig,axes = plt.subplots(1,3,figsize=(15,4.8),constrained_layout=True)
    for ax,payload in zip(axes,(8,1024,16384)):
        for offset,group,label,color in ((-.19,before,'Historical automatic TCP','#ae4054'),
                                         (.19,after,'ib0 only','#277bac')):
            data = [group[layout,payload,'Bruck'] for layout in layouts]
            mid = np.array([median(v) for v in data])
            low,high = np.percentile(data,(25,75),axis=1)
            ax.bar(x+offset,mid,.36,label=label,color=color,
                   yerr=np.array([mid-low,high-mid]),capsize=2)
        ax.set_yscale('log')
        ax.set_xticks(x,layouts,rotation=35,ha='right')
        size_label = '8 B' if payload == 8 else f'{payload//1024} KiB'
        ax.set_title(f'{size_label} per active rank')
        ax.set_xlabel('Active ranks per node')
        ax.set_ylabel('Radix-3 median latency (µs)')
        ax.grid(axis='y',alpha=.2)
        ax.set_axisbelow(True)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='outside lower center', ncol=2, frameon=False)
    fig.suptitle(f'Uneven extension: {len(baseline_paths)} historical vs {len(ib0_paths)} ib0 allocations\n'
                 'Same algorithm and 64 KiB eager limit; whiskers are batch quartiles')
    save(fig,output,'uneven-transport-comparison')
    print('Validated matching source, hosts, layouts and timing settings across both cohorts')
    for row in summary:
        if row[1:3] == (16384,'Bruck'):
            print(f'{row[0]}: {row[5]:.2f} -> {row[6]:.2f} µs; {row[7]:.2f}x')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path,nargs='+',required=True)
    parser.add_argument('--ib0',type=Path,nargs='+',required=True)
    parser.add_argument('--output',type=Path,default=Path(__file__).parent/'figures-uneven-transport')
    args = parser.parse_args()
    try:
        compare(args.baseline,args.ib0,args.output)
    except (OSError,ValueError) as error:
        parser.error(str(error))

if __name__ == '__main__': main()
