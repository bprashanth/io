"""The desktop app imports the core only as a pinned silo checkout called through `idli` (desktop/core.py,
core.lock; silo docs/clients.md). A stub core stands in for silo, so this runs anywhere with no network."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
CORE_PY = APP / 'desktop' / 'core.py'
SHIM = APP / 'desktop' / 'idli'


def stub_core(root, contract, commit='0' * 40):
    """A folder shaped like silo: core/idli answers `version -o json` and echoes anything else."""
    cli = root / 'core' / 'idli'
    cli.parent.mkdir(parents=True)
    cli.write_text('#!/bin/sh\nif [ "$1" = version ]; then echo \'{"core": "9.9.9", "contract": %d, "commit": "%s"}\'; '
                   'else echo "core got: $*"; fi\n' % (contract, commit))
    cli.chmod(cli.stat().st_mode | stat.S_IEXEC)


def run(args, **env):
    return subprocess.run(args, capture_output=True, text=True, timeout=60,
                          env={**os.environ, 'IDLI_HOME': env.pop('home'), **env})


@unittest.skipIf(sys.platform.startswith('win'), 'the alpha is Linux and macOS only')
class CoreImport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.lock = json.loads((APP / 'core.lock').read_text())

    def test_lock_is_well_formed(self):
        self.assertRegex(self.lock['commit'], r'^[0-9a-f]{40}$')
        self.assertIsInstance(self.lock['contract'], int)
        self.assertTrue(self.lock['repo'].endswith('silo.git'))

    def test_dev_checkout_with_matching_contract_runs_idli(self):
        stub_core(self.tmp / 'silo', self.lock['contract'])
        p = run([str(SHIM), 'list', 'mail', '--count'], home=str(self.tmp), IDLI_CORE=str(self.tmp / 'silo'))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), 'core got: list mail --count')

    def test_contract_mismatch_is_refused(self):
        stub_core(self.tmp / 'silo', self.lock['contract'] + 1)
        p = run([str(SHIM), 'list', 'mail'], home=str(self.tmp), IDLI_CORE=str(self.tmp / 'silo'))
        self.assertEqual(p.returncode, 1)
        self.assertIn('speaks contract', p.stderr)
        self.assertNotIn('core got', p.stdout)

    def test_pinned_core_at_wrong_commit_is_refused(self):
        pinned = self.tmp / 'core' / self.lock['commit'][:12]
        stub_core(pinned, self.lock['contract'], commit='f' * 40)
        p = run([sys.executable, str(CORE_PY)], home=str(self.tmp))
        self.assertEqual(p.returncode, 1)
        self.assertIn('the lock says', p.stderr)

    def test_missing_core_says_how_to_fetch(self):
        p = run([str(SHIM), 'help'], home=str(self.tmp))
        self.assertEqual(p.returncode, 1)
        self.assertIn('fetch', p.stderr)

    def test_no_core_copy_in_the_app(self):
        """The core's code lives in silo only: the app must not grow its own idlicli or record store again."""
        self.assertFalse((APP / 'lib' / 'idlicli.py').exists())
        self.assertFalse((APP / 'lib' / 'recstore.py').exists())


if __name__ == '__main__':
    unittest.main()
