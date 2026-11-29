"""The desktop app's remote core: pair through Signal, then desktop/idli runs on silo's API (bridges/api in silo).
A stand-in API plays the server here; silo's own tests cover the real one (bridges/api/test_api.py)."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
CORE_PY = APP / 'desktop' / 'core.py'
SHIM = APP / 'desktop' / 'idli'


class FakeApi:
    def __init__(self, contract=1):
        self.contract, self.claims, self.calls, self.revoked = contract, 0, [], False
        self.sync_polls, self.sync_started = 0, 0
        api = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == '/v1/sync':
                    api.sync_polls += 1
                    gm = {'step': 'sync gmail', 'exit': 0, 'said': 'mail: 12 new'}
                    dr = {'step': 'sync drive', 'exit': 0, 'said': 'files: 3 listed'}
                    return self._send(200, {'state': 'running', 'done': [gm]} if api.sync_polls < 2 else
                                      {'state': 'done', 'done': [gm, dr]})
                self._send(200, {'core': '0.6.0', 'contract': api.contract, 'commit': None})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'] or 0)) or b'{}')
                if self.path == '/v1/pair/start':
                    return self._send(200, {'pair_id': 'p1', 'code': '123456', 'poll': 's3cret', 'say': ''})
                if self.path == '/v1/pair/claim':
                    api.claims += 1   # the person sends `pair 123456` on Signal before the second poll
                    if body.get('poll') != 's3cret':
                        return self._send(410, {'status': 'expired'})
                    return self._send(202, {'status': 'pending'}) if api.claims < 2 else \
                        self._send(200, {'status': 'ok', 'token': 'idd_tok', 'device_id': 'd1',
                                         'google_email': 'a@example.org'})
                if self.path == '/v1/sync':
                    api.sync_started += 1
                    return self._send(202, {'state': 'running', 'done': []})
                if self.path == '/v1/idli':
                    if api.revoked or self.headers.get('Authorization') != 'Bearer idd_tok':
                        return self._send(401, {'error': 'not paired'})
                    api.calls.append(body['args'])
                    return self._send(200, {'exit': 3, 'stdout': 'server says: ' + ' '.join(body['args']) + '\n',
                                            'stderr': 'a note\n'})
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.url = f'http://127.0.0.1:{self.srv.server_address[1]}'
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def run(args, home, **env):
    e = {k: v for k, v in os.environ.items() if k not in ('IDLI_CORE', 'IDLI_HOME')}
    return subprocess.run(args, capture_output=True, text=True, timeout=60, env={**e, 'IDLI_HOME': str(home), **env})


@unittest.skipIf(sys.platform.startswith('win'), 'the alpha is Linux and macOS only')
class RemoteCore(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.api = FakeApi()

    def tearDown(self):
        self.api.close()

    def test_pair_then_idli_runs_on_the_server(self):
        p = run([sys.executable, str(CORE_PY), 'pair', self.api.url, '--label', 'test laptop'], self.home)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('/pair 123456', p.stdout)
        self.assertIn("a@example.org's workspace", p.stdout)
        f = self.home / 'config' / 'core-remote.json'
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.assertNotIn('idd_tok', p.stdout + p.stderr)          # the token is never printed
        p = run([str(SHIM), 'list', 'mail', '--count'], self.home)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (3, 'server says: list mail --count\n', 'a note\n'))
        self.assertEqual(self.api.calls, [['list', 'mail', '--count']])
        self.assertIn('paired as a@example.org', run([sys.executable, str(CORE_PY)], self.home).stdout)

    def test_sync_when_paired_uses_the_servers_sync(self):
        """Paired, `desktop/idli sync` is POST /v1/sync (the scope from the setup page), never `idli sync` itself."""
        run([sys.executable, str(CORE_PY), 'pair', self.api.url], self.home)
        p = run([str(SHIM), 'sync', 'gmail'], self.home, IDLI_SYNC_POLL='0.05')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, 'sync gmail: mail: 12 new\nsync drive: files: 3 listed\n')
        self.assertEqual((self.api.sync_started, self.api.calls), (1, []))

    def test_revoked_pairing_says_how_to_pair_again(self):
        run([sys.executable, str(CORE_PY), 'pair', self.api.url], self.home)
        self.api.revoked = True
        p = run([str(SHIM), 'help'], self.home)
        self.assertEqual(p.returncode, 1)
        self.assertIn("isn't paired any more", p.stderr)

    def test_contract_mismatch_refuses_to_pair(self):
        self.api.contract = 2
        p = run([sys.executable, str(CORE_PY), 'pair', self.api.url], self.home)
        self.assertEqual(p.returncode, 1)
        self.assertIn('speaks contract 2', p.stderr)
        self.assertFalse((self.home / 'config' / 'core-remote.json').exists())

    def test_idli_core_overrides_and_unpair_forgets(self):
        run([sys.executable, str(CORE_PY), 'pair', self.api.url], self.home)
        dev = self.home / 'silo' / 'core'
        dev.mkdir(parents=True)
        (dev / 'idli').write_text('#!/bin/sh\nif [ "$1" = version ]; then echo \'{"core":"0.6.0","contract":1,'
                                  '"commit":null}\'; else echo local; fi\n')
        (dev / 'idli').chmod(0o755)
        self.assertEqual(run([str(SHIM), 'help'], self.home, IDLI_CORE=str(dev.parent)).stdout, 'local\n')
        run([sys.executable, str(CORE_PY), 'unpair'], self.home)
        self.assertFalse((self.home / 'config' / 'core-remote.json').exists())


if __name__ == '__main__':
    unittest.main()
