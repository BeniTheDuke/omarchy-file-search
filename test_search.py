import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import search


class SearchTests(unittest.TestCase):
    def test_launcher_returns_while_application_keeps_output_open(self):
        launcher = (
            'import subprocess, sys; from pathlib import Path; '
            'child = subprocess.Popen([sys.executable, "-c", '
            '"import time; time.sleep(30)"]); '
            'Path(sys.argv[1]).write_text(str(child.pid))'
        )
        with tempfile.TemporaryDirectory() as directory:
            pidfile = Path(directory) / 'application.pid'
            try:
                search.run_launcher([sys.executable, '-c', launcher, str(pidfile)], timeout=1)
                # The launcher returned even though its application is alive.
                os.kill(int(pidfile.read_text()), 0)
            finally:
                if pidfile.exists():
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(int(pidfile.read_text()), signal.SIGTERM)

    def test_launcher_preserves_bounded_error_diagnostics(self):
        command = [sys.executable, '-c',
                   'import sys; sys.stderr.write("launch failed: " + "x" * 10000); sys.exit(7)']
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            search.run_launcher(command)
        self.assertEqual(raised.exception.returncode, 7)
        self.assertTrue(raised.exception.stderr.startswith(b'launch failed: '))
        self.assertEqual(len(raised.exception.stderr), 4096)

    def test_genuinely_hung_launcher_still_times_out(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            search.run_launcher([sys.executable, '-c', 'import time; time.sleep(30)'], timeout=.2)

    def test_start_failure_reaches_ui_as_json_error(self):
        failure = subprocess.CalledProcessError(1, ['gio', 'open'], stderr=b'No default application')
        output = io.StringIO()
        with patch.object(sys, 'argv', ['search.py', 'open', '/tmp/example.md']), \
             patch.object(search, 'act', side_effect=failure), contextlib.redirect_stdout(output):
            search.main()
        self.assertEqual(json.loads(output.getvalue()), {'error': 'No default application'})

    def test_reveal_fallback_uses_safe_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'example.md'
            path.touch()
            with patch.object(search, 'windows', return_value=[]), \
                 patch.object(search.Gio, 'bus_get_sync', side_effect=search.GLib.Error('unavailable')), \
                 patch.object(search, 'run_launcher') as launch:
                self.assertEqual(search.act('reveal', str(path)), {'ok': True})
            launch.assert_called_once_with(['gio', 'open', path.parent.as_uri()])

    def test_reveal_focus_targets_file_manager_owner(self):
        old = [{"pid": 7, "mapped": True, "address": "0xa", "title": "Other", "focusHistoryID": 0}]
        new = old + [
            {"pid": 8, "mapped": True, "address": "0xb", "title": "Notes", "focusHistoryID": 0},
            {"pid": 7, "mapped": True, "address": "0xc", "title": "Notes", "focusHistoryID": 2},
        ]
        self.assertEqual(search.reveal_window(new, old, 7, "Notes")["address"], "0xc")
        self.assertEqual(search.reveal_window(new, new, 7, "Notes")["address"], "0xc")
        self.assertIsNone(search.reveal_window(new, old, 9, "Notes"))

    def test_actions_preserve_special_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'ü "quote" $(false).txt'
            path.touch()
            with patch.object(search.subprocess, 'run') as run:
                search.act('open', str(path))
                self.assertEqual(run.call_args.args[0], ['gio', 'open', path.as_uri()])
                search.act('copy', str(path))
                self.assertEqual(run.call_args.kwargs['input'], str(path).encode())
            with self.assertRaises(ValueError):
                search.act('open', str(path) + '.missing')

if __name__ == '__main__':
    unittest.main()
