"""Transport metadata and separation checks for uneven-rank plots."""
import tempfile
import unittest
from pathlib import Path
from plot_uneven import read_transport, plot_jobs

BASELINE = Path(__file__).parent/'35660.master.local.log'

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/'new-job.log'
    def tearDown(self):
        self.temp.cleanup()
    def test_legacy_baseline(self):
        self.assertEqual(read_transport(BASELINE), (('tcp','auto','65536','65536','ob1'),False))
    def test_explicit_ib0(self):
        self.path.write_text('UNEVEN_TRANSPORT,tcp,ib0,65536,65536,ob1\n')
        self.assertEqual(read_transport(self.path), (('tcp','ib0','65536','65536','ob1'),True))
    def test_duplicate_metadata(self):
        self.path.write_text('UNEVEN_TRANSPORT,tcp,ib0,65536,65536,ob1\n'*2)
        with self.assertRaises(ValueError): read_transport(self.path)
    def test_invalid_limit(self):
        self.path.write_text('UNEVEN_TRANSPORT,tcp,ib0,0,65536,ob1\n')
        with self.assertRaises(ValueError): read_transport(self.path)
    def test_mixed_transports_rejected(self):
        self.path.write_text('UNEVEN_TRANSPORT,tcp,ib0,65536,65536,ob1\n' + BASELINE.read_text())
        with self.assertRaisesRegex(ValueError, 'TCP transports differ'):
            plot_jobs([BASELINE,self.path], Path(self.temp.name)/'plots')

if __name__ == '__main__': unittest.main()
