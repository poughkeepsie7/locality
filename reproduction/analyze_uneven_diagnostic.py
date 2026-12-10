#!/usr/bin/env python3
"""Validate and analyze the separate uneven-rank transport/threshold diagnostic."""
import argparse
import csv
from collections import defaultdict
from math import isfinite
from pathlib import Path
from statistics import median
from plot_common import np, plt, save, write_csv

SIZES = (1024, 8192, 12288, 15360, 16320, 16352, 16368, 16376, 16380, 16384,
         16388, 16400, 16448, 17408, 21824, 21840, 21844, 21848, 24576, 32752,
         32768, 32784, 34816)
LAYOUTS = ('2+2+2+2', '3+2+2+1', '3+3+1+1', '4+2+1+1',
           '3+3+3+3', '4+3+3+2', '4+4+2+2', '4+4+3+1')
CONTROLS = ('auto64', 'ib064', 'auto128', 'ib0128')
METHODS = ('Bruck', 'Leader', 'MPI')
COLORS = dict(zip(CONTROLS, ('#ae4054', '#277bac', '#d99a31', '#37845c')))


def read_log(path):
    lines = path.read_text().splitlines()
    if lines.count('UNEVEN_DIAG_DONE') != 1:
        raise ValueError('Job is incomplete: expected UNEVEN_DIAG_DONE exactly once')
    controls, completed, verified, samples, blocks = {}, set(), set(), {}, {}
    placements = defaultdict(list)
    mca = {}
    active = None
    for row in csv.reader(lines):
        if not row:
            continue
        if row[0] == 'DIAG_BEGIN':
            _, p, c, iters, warmups, batches, seed = row
            active = (int(p), c)
            if active in controls or tuple(map(int, (iters, warmups, batches, seed))) != (32, 5, 3, 8173 + int(p)):
                raise ValueError('Duplicate or unexpected diagnostic configuration')
            controls[active] = True
        elif row[0] == 'MCA':
            if (active, row[1]) in mca:
                raise ValueError('Duplicate MCA record')
            mca[active, row[1]] = row[2]
        elif row[0] == 'DIAG_COMPLETE':
            key = (int(row[1]), row[2])
            if key in completed:
                raise ValueError('Duplicate completion')
            completed.add(key)
        elif row[0] == 'DIAG_VERIFIED':
            key = (int(row[1]), row[2], row[3], int(row[4]))
            if key in verified:
                raise ValueError('Duplicate correctness marker')
            verified.add(key)
        elif row[0] == 'DIAG_BATCH':
            _, p, c, layout, size, method, batch, us = row
            key = (int(p), c, layout, int(size), method, int(batch))
            value = float(us)
            if key in samples or not isfinite(value) or value <= 0:
                raise ValueError('Invalid or duplicate timing')
            samples[key] = value
        elif row[0] == 'NODE_BLOCK':
            _, p, c, layout, size, node, size_bytes = row
            key = (int(p), c, layout, int(size), int(node))
            if key in blocks or int(size_bytes) != int(layout.split('+')[int(node)]) * int(size):
                raise ValueError('Incorrect or duplicate node-block record')
            blocks[key] = int(size_bytes)
        elif row[0] == 'PLACEMENT':
            placements[active, row[1]].append(row)
    expected_controls = {(p, c) for p in (1, 2) for c in CONTROLS}
    expected_verified = {(p, c, l, s) for p, c in expected_controls for l in LAYOUTS for s in SIZES}
    expected_samples = {(*k, m, b) for k in expected_verified for m in METHODS for b in (1, 2, 3)}
    expected_blocks = {(*k, n) for k in expected_verified for n in range(4)}
    if set(controls) != expected_controls or completed != expected_controls:
        raise ValueError('Missing controls or completion markers')
    if verified != expected_verified or set(samples) != expected_samples or set(blocks) != expected_blocks:
        raise ValueError('Incomplete or unexpected correctness, timing, or message-size grid')
    for key in expected_controls:
        p, c = key
        expected_eager = '131072' if c.endswith('128') else '65536'
        if mca.get((key, 'OMPI_MCA_btl_tcp_eager_limit')) != expected_eager:
            raise ValueError('Incorrect eager limit')
        expected_interface = 'ib0' if c.startswith('ib0') else '<unset>'
        if mca.get((key, 'OMPI_MCA_btl_tcp_if_include')) != expected_interface:
            raise ValueError('Incorrect TCP interface control')
        if mca.get((key, 'OMPI_MCA_btl_tcp_rndv_eager_limit')) != '65536':
            raise ValueError('Rendezvous fragment limit changed')
        for layout in LAYOUTS:
            rows = placements[key, layout]
            ranks = sum(map(int, layout.split('+')))
            if len(rows) != ranks or {int(r[2]) for r in rows} != set(range(ranks)):
                raise ValueError('Incomplete rank placement')
            if len({(r[6], int(r[7])) for r in rows}) != ranks:
                raise ValueError('Active ranks share a CPU')
            counts = defaultdict(int)
            for r in rows:
                counts[r[6]] += 1
            if sorted(counts.values()) != sorted(map(int, layout.split('+'))):
                raise ValueError('Incorrect host rank counts')
    return samples


def analyze(path, output):
    samples = read_log(path)
    output.mkdir(parents=True, exist_ok=True)
    grouped = defaultdict(list)
    for (p, c, layout, size, method, batch), us in sorted(samples.items()):
        grouped[p, c, layout, size, method].append(us)
    medians = {k: median(v) for k, v in grouped.items()}
    write_csv(output / 'samples.csv', ('pass', 'control', 'layout', 'bytes_per_rank', 'method', 'batch', 'time_us'),
              [(*k, v) for k, v in sorted(samples.items())])
    write_csv(output / 'summary.csv', ('pass', 'control', 'layout', 'bytes_per_rank', 'method', 'batches', 'median_us', 'p25_us', 'p75_us'),
              [(*k, len(v), median(v), *np.percentile(v, (25, 75))) for k, v in sorted(grouped.items())])
    ratios = []
    for p in (1, 2):
        for layout in LAYOUTS:
            for size in SIZES:
                for method in METHODS:
                    for a, b in (('auto64', 'ib064'), ('auto128', 'ib0128'), ('auto64', 'auto128'), ('ib064', 'ib0128')):
                        ratios.append((p, layout, size, method, a, b,
                                       medians[p,a,layout,size,method] / medians[p,b,layout,size,method]))
    write_csv(output / 'control_ratios.csv', ('pass', 'layout', 'bytes_per_rank', 'method', 'numerator', 'denominator', 'ratio_of_medians'), ratios)
    adjacent = []
    for p in (1, 2):
        for c in CONTROLS:
            for layout in LAYOUTS:
                for method in METHODS:
                    for before, after in zip(SIZES, SIZES[1:]):
                        a, b = (medians[p,c,layout,s,method] for s in (before, after))
                        adjacent.append((p,c,layout,method,before,after,a,b,b/a))
    write_csv(output / 'adjacent_ratios.csv', ('pass','control','layout','method','before_bytes','after_bytes','before_us','after_us','slowdown'), adjacent)
    for window, low, high in (('16k', 15360, 17408), ('32k', 24576, 34816), ('full', 8192, 34816)):
        sizes = [s for s in SIZES if low <= s <= high]
        fig, axes = plt.subplots(2, 4, figsize=(16, 8), constrained_layout=True)
        for ax, layout in zip(axes.flat, LAYOUTS):
            for c in CONTROLS:
                for p in (1,2):
                    ax.plot(np.array(sizes)/1024, [medians[p,c,layout,s,'Bruck'] for s in sizes],
                            color=COLORS[c], ls='-' if p == 1 else '--', marker='.',
                            label=c if p == 1 else None)
            ax.set_title(layout)
            ax.set_yscale('log')
            ax.set_xlabel('Bytes per active rank (KiB)')
            ax.set_ylabel('Radix-3 latency (µs)')
            ax.grid(alpha=.2)
        axes[0,0].legend(fontsize=8)
        fig.suptitle('Uneven-rank cause diagnostic: same algorithm, interface/eager controls\n'
                     'Solid: pass 1; dashed: pass 2. Passes share one allocation.')
        save(fig, output, 'uneven-diagnostic-' + window)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), constrained_layout=True)
    labels = {'auto64': 'Automatic TCP, 64 KiB eager', 'ib064': 'ib0 only, 64 KiB eager',
              'auto128': 'Automatic TCP, 128 KiB eager', 'ib0128': 'ib0 only, 128 KiB eager'}
    for ax, center, low, high in ((axes[0], 16384, 16320, 16448), (axes[1], 32768, 32752, 32784)):
        sizes = [size for size in SIZES if low <= size <= high]
        for c in CONTROLS:
            for p in (1, 2):
                ax.plot([size-center for size in sizes],
                        [medians[p,c,'4+4+2+2',size,'Bruck']/1000 for size in sizes],
                        color=COLORS[c], ls='-' if p == 1 else '--', marker='.',
                        label=labels[c] if p == 1 else None)
        ax.set_title(f'Around {center//1024} KiB per rank')
        ax.set_xlabel(f'Payload minus {center//1024} KiB (bytes per rank)')
        ax.set_ylabel('Radix-3 latency (ms)')
        ax.grid(alpha=.2)
        ax.axvline(0, color='#777777', lw=.7, ls=':')
    handles, legend_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, legend_labels, loc='outside lower center', ncol=2, frameon=False, fontsize=9)
    fig.suptitle('Uneven-rank cause diagnostic: 4+4+2+2 layout\n'
                 'Solid: pass 1; dashed: pass 2; same allocation and unchanged algorithm')
    save(fig, output, 'uneven-diagnostic-cause')
    print(f'Validated {len(samples)} batches, 1,472 correctness cases, eight controls; outputs: {output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--output', type=Path, default=Path(__file__).parent/'figures-uneven-diagnostic')
    args = parser.parse_args()
    try:
        analyze(args.log, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))

if __name__ == '__main__':
    main()
