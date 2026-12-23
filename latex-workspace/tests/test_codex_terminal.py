"""No Codex login or real model is used by these tests."""
import base64
import json
import os
from pathlib import Path
import queue
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codex_terminal
import server


class EchoClient:
    """Replace only the PTY client. Exercise real HTTP streaming and control."""
    def __init__(self, project, command, env, size):
        self.command, self.project = command, project
        self.key = os.urandom(16).hex()
        self.lines = queue.Queue()
        self.closed = False
        self.sizes = [size]
        self.lines.put(b'\x1b[?2004hFolio test terminal\r\n')

    def write(self, data, size):
        if size:
            self.sizes.append(size)
        if data:
            self.lines.put(data)

    def output(self):
        while not self.closed:
            try:
                yield self.lines.get(timeout=.25)
            except queue.Empty:
                yield b''

    def close(self):
        self.closed = True


class BridgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        paper = self.root / 'sample paper'
        paper.mkdir()
        (paper / 'main.tex').write_text('First sentence.\nSecond line.\n')
        (paper / 'other.tex').write_text('Another section.\n')
        self.workspace = server.Workspace(self.root, ai_config_path=self.root / 'model.json')
        self.project = next(iter(self.workspace.projects))
        self.terminal = server.CodexTerminal(self.workspace, server.APIError)
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.http.workspace = self.workspace
        self.http.codex = self.terminal
        self.url = 'http://127.0.0.1:' + str(self.http.server_port)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.data = dict(project=self.project, cols=90, rows=30)

    def stop(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()

    def mock_pty(self):
        self.terminal.tools = Mock(return_value=(['tmux', '-L', 'folio-test'], '/bin/codex', {},
                                                 self.workspace.project(self.project)))
        def tmux(args, _env):
            if 'kill-session' in args:
                for c in self.terminal.clients.values():
                    c.close()
            return Mock(returncode=int('has-session' in args and not self.running))
        self.running = False
        self.terminal.run = Mock(side_effect=tmux)
        stub = patch.object(codex_terminal, 'Attachment', EchoClient)
        stub.start()
        self.addCleanup(stub.stop)

    def post(self, action, body=None, **extra):
        headers = {'Origin': self.url, 'Content-Type': 'application/json', 'X-Folio-Terminal': '1', **extra}
        return urlopen(Request(self.url + '/api/codex/' + action, headers=headers,
                               data=json.dumps(body or self.data).encode()), timeout=5)

    def test_strict_local_origin_and_opt_in(self):
        for headers in [{'Origin': ''}, {'Origin': 'https://example.org'}, {'X-Folio-Terminal': ''},
                        {'Origin': 'http://bad.test', 'Host': 'bad.test'}]:
            with self.subTest(headers=headers), self.assertRaises(HTTPError) as failure:
                self.post('connect', **headers)
            self.assertEqual(failure.exception.code, 403)
        self.http.codex = None
        with self.assertRaises(HTTPError) as failure:
            self.post('connect')
        self.assertEqual(failure.exception.code, 403)

    def test_new_session_stream_input_resize_and_stop(self):
        self.mock_pty()
        with self.post('connect', dict(self.data, command='unused', path='../')) as stream:
            key = stream.headers['X-Folio-Key']
            self.assertEqual(stream.readline(), b'\n')
            self.assertIn(b'Folio test terminal', base64.b64decode(stream.readline()))
            command = self.terminal.run.call_args.args[0]
            self.assertIn('new-session', command)
            self.assertEqual(command[command.index('-c') + 1], str(self.workspace.project(self.project)))
            self.assertNotIn('unused', command)
            self.assertIn('workspace-write', command)
            self.assertIn('on-request', command)
            self.assertNotIn('danger-full-access', command)
            message = '논문 @main.tex\t\x1b[A\r'
            data = dict(project=self.project, key=key, input=message, cols=110, rows=45)
            for wrong in [dict(data, key='bad'), dict(data, project='unknown'), dict(data, rows=-5),
                          dict(data, cols=True), dict(data, input='a' * 65537)]:
                with self.assertRaises(HTTPError):
                    self.post('input', wrong)
            self.post('input', data).close()
            self.assertEqual(base64.b64decode(stream.readline()).decode(), message)
            self.assertEqual(self.terminal.clients[key].sizes[-1], (110, 45))
            self.post('stop', data).close()
            self.assertIn('kill-session', self.terminal.run.call_args.args[0])

    def test_rejoin_never_starts_an_extra_session(self):
        self.mock_pty()
        with self.assertRaises(HTTPError) as failure:
            self.post('connect', dict(self.data, resumeOnly=True))
        self.assertEqual(failure.exception.code, 404)
        self.running = True
        self.post('connect').close()
        for call in self.terminal.run.call_args_list:
            self.assertIn('has-session', call.args[0])

    @unittest.skipUnless(os.name == 'posix' and shutil.which('tmux'), 'requires Linux/WSL tmux')
    def test_real_tmux_with_offline_cli(self):
        # Use a temporary stub in place of the Codex executable, with no model calls.
        cli = self.root / 'codex'
        cli.write_text('#!/bin/sh\nprintf "ready-pty\\n"\nwhile read -r line; do echo "received-$line"; done\n')
        cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ['PATH']):
            command, resolved, env, _ = self.terminal.tools(self.project)
            self.assertEqual(Path(resolved), cli)
            self.addCleanup(self.terminal.run, [*command, 'kill-session', '-t', '=codex'], env)
            with self.post('connect') as stream:
                body = dict(self.data, key=stream.headers['X-Folio-Key'], input='hello\r')
                output = b''
                sent = False
                for _ in range(12):
                    line = stream.readline()
                    if not line:
                        break
                    output += base64.b64decode(line)
                    if b'ready-pty' in output and not sent:
                        self.post('input', body).close()
                        sent = True
                    if b'received-hello' in output:
                        break
                self.assertIn(b'received-hello', output)
                self.post('stop', body).close()


if __name__ == '__main__':
    unittest.main()
