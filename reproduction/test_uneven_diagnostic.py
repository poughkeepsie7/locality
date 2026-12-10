"""Checks that incomplete or misconfigured diagnostic data cannot be accepted."""
import tempfile
import unittest
from pathlib import Path
from analyze_uneven_diagnostic import read_log, SIZES, LAYOUTS, CONTROLS, METHODS


def fixture():
    lines = []
    for p in (1, 2):
        for c in CONTROLS:
            lines.append(f'DIAG_BEGIN,{p},{c},32,5,3,{8173+p}')
            for key, value in (('btl_tcp_eager_limit', 131072 if c.endswith('128') else 65536),
                               ('btl_tcp_rndv_eager_limit', 65536),
                               ('btl_tcp_if_include', 'ib0' if c.startswith('ib0') else '<unset>')):
                lines.append(f'MCA,OMPI_MCA_{key},{value}')
            for layout in LAYOUTS:
                rank = 0
                for node, count in enumerate(map(int, layout.split('+'))):
                    for slot in range(count):
                        lines.append(f'PLACEMENT,{layout},{rank},{node*4+slot},{node},{slot},host{node},{slot},{slot}')
                        rank += 1
                for size in SIZES:
                    lines.append(f'DIAG_VERIFIED,{p},{c},{layout},{size}')
                    for node, count in enumerate(map(int, layout.split('+'))):
                        lines.append(f'NODE_BLOCK,{p},{c},{layout},{size},{node},{count*size}')
                    for method in METHODS:
                        for b in (1,2,3):
                            lines.append(f'DIAG_BATCH,{p},{c},{layout},{size},{method},{b},100')
            lines.append(f'DIAG_COMPLETE,{p},{c}')
    return lines + ['UNEVEN_DIAG_DONE']


class ValidationTests(unittest.TestCase):
    def read(self, lines):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'job.log'
            path.write_text('\n'.join(lines))
            return read_log(path)

    def test_complete(self):
        self.assertEqual(len(self.read(fixture())), 13248)

    def test_incomplete(self):
        with self.assertRaises(ValueError): self.read(fixture()[:-1])

    def test_missing_batch(self):
        lines = fixture()
        lines.pop(next(i for i,s in enumerate(lines) if s.startswith('DIAG_BATCH,')))
        with self.assertRaises(ValueError): self.read(lines)

    def test_duplicate_batch(self):
        lines = fixture()
        lines.append(next(s for s in lines if s.startswith('DIAG_BATCH,')))
        with self.assertRaises(ValueError): self.read(lines)

    def test_wrong_interface(self):
        lines = [s.replace('MCA,OMPI_MCA_btl_tcp_if_include,ib0', 'MCA,OMPI_MCA_btl_tcp_if_include,eth0') for s in fixture()]
        with self.assertRaises(ValueError): self.read(lines)

    def test_wrong_block_size(self):
        lines = fixture()
        i = next(i for i,s in enumerate(lines) if s.startswith('NODE_BLOCK,'))
        lines[i] = lines[i].rsplit(',',1)[0] + ',1'
        with self.assertRaises(ValueError): self.read(lines)

if __name__ == '__main__': unittest.main()
