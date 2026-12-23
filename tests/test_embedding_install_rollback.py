"""Local-only tests for publication of verified embedding installations."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from tools import setup_local_embeddings as setup

class EmbeddingInstallRollback(unittest.TestCase):
    def fixture(self, root, value):
        root.mkdir()
        for name in ('assets',setup.abi()):
            (root/name).mkdir()
            (root/name/'sentinel').write_text(value,encoding='utf-8')
        (root/('enabled-'+setup.abi())).write_text(value,encoding='utf-8')

    def assert_value(self,root,value):
        for name in ('assets',setup.abi()):
            self.assertEqual((root/name/'sentinel').read_text('utf-8'),value)
        self.assertEqual((root/('enabled-'+setup.abi())).read_text('utf-8'),value)

    def test_partial_publish_restores_old_install_and_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            base,candidate=Path(tmp)/'base',Path(tmp)/'candidate'
            self.fixture(base,'old');self.fixture(candidate,'new')
            original=Path.replace
            def fail_one(path,target):
                if path == candidate/setup.abi():
                    raise OSError('injected move failure')
                return original(path,target)
            with patch.object(Path,'replace',fail_one):
                with self.assertRaises(OSError):setup.publish_candidate(base,candidate)
            self.assert_value(base,'old');self.assert_value(candidate,'new')

    def test_verified_candidate_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            base,candidate=Path(tmp)/'base',Path(tmp)/'candidate'
            self.fixture(base,'old');self.fixture(candidate,'new')
            setup.publish_candidate(base,candidate)
            self.assert_value(base,'new')
            self.assertFalse(list(base.glob('previous-*')))
