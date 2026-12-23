"""Check the WSL installer without downloading anything or reading credentials."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import setup_codex as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.env = {'PATH': '/usr/bin:/bin'}
        for stub in (patch.object(Path, 'home', return_value=self.home),
                     patch.object(setup, 'cli_environment', return_value=self.env),
                     patch.object(setup.shutil, 'which', side_effect=lambda name, path: '/usr/bin/' + name),
                     patch('builtins.print')):
            stub.start()
            self.addCleanup(stub.stop)
        runner = patch.object(setup.subprocess, 'run')
        self.run = runner.start()
        self.addCleanup(runner.stop)

    def test_signed_in_user_skips_download_and_login(self):
        self.run.return_value.returncode = 0
        setup.setup()
        self.assertEqual([c.args[0] for c in self.run.call_args_list],
                         [['/usr/bin/codex', '--version'], ['/usr/bin/codex', 'login', 'status']])

    def test_device_login_rechecks_status(self):
        self.run.side_effect = [Mock(returncode=n) for n in (0, 1, 0, 0)]
        setup.setup(device_auth=True)
        self.assertEqual(self.run.call_args_list[2].args[0], ['/usr/bin/codex', 'login', '--device-auth'])
        self.assertEqual(self.run.call_args_list[3].args[0], ['/usr/bin/codex', 'login', 'status'])

    def test_curl_download_finishes_before_shell_starts(self):
        script = b'#!/bin/sh\nexit 0\n'
        self.run.return_value.stdout = script
        setup.install(self.env)
        download, execute = self.run.call_args_list
        self.assertEqual(download.args[0][0], '/usr/bin/curl')
        self.assertEqual(download.args[0][-1], 'https://chatgpt.com/codex/install.sh')
        self.assertTrue(download.kwargs['check'])
        self.assertEqual(execute.args[0], ['/bin/sh'])
        self.assertEqual(execute.kwargs['input'], script)

    def test_http_error_or_html_never_runs_shell(self):
        self.run.side_effect = subprocess.CalledProcessError(22, 'curl')
        with self.assertRaises(subprocess.CalledProcessError):
            setup.install(self.env)
        self.run.assert_called_once()
        self.run.reset_mock(side_effect=True)
        self.run.return_value.stdout = b'<html>Forbidden</html>'
        with self.assertRaises(RuntimeError):
            setup.install(self.env)
        self.run.assert_called_once()

    def test_existing_file_is_not_replaced(self):
        dest = self.home / '.local/bin/codex'
        dest.parent.mkdir(parents=True)
        dest.write_text('existing')
        with self.assertRaises(RuntimeError):
            setup.install(self.env)
        self.run.assert_not_called()
        self.assertEqual(dest.read_text(), 'existing')
