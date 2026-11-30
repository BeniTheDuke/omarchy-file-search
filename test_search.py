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
    def test_lookup_emits_index_before_starting_disk_scan(self):
        indexed = {"results": [{"path": "/example/indexed"}], "more": False}
        extra = {"results": [{"path": "/example/unindexed"}], "more": False}
        with patch.object(search, "search", return_value=indexed), \
             patch.object(search, "scan_names", return_value=extra) as scan:
            batches = search.lookup("example", "contents")
            self.assertEqual(next(batches), {**indexed, "scanning": True})
            scan.assert_not_called()
            self.assertEqual(list(batches), [extra])
            scan.assert_called_once_with("example", {"/example/indexed"}, limit=search.LIMIT - 1)

    def test_disk_scan_finds_unindexed_names_inside_git_projects(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / 'Bewerbungen'
            project.mkdir()
            (project / '.git').mkdir()
            document = project / 'Bewerbungen.ods'
            document.touch()
            (root / '.private').mkdir()
            (root / '.private' / 'Bewerbungen-secret.txt').touch()
            reply = search.scan_names('bewerbungen', root=root)
            paths = {row['path'] for row in reply['results']}
            self.assertEqual(paths, {str(project), str(document)})
            self.assertFalse(reply['more'])

    def test_disk_scan_excludes_indexed_matches_and_supports_multiple_terms(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            indexed = root / 'Annual Report 2026.pdf'
            unindexed = root / 'Report Annual.txt'
            indexed.touch()
            unindexed.touch()
            reply = search.scan_names('report annual', [str(indexed)], root=root)
            self.assertEqual([row['path'] for row in reply['results']], [str(unindexed)])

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

    def test_literal_paths_and_fts(self):
        path = '/tmp/Grüezi "quote" $(touch nope) #?.txt'
        self.assertEqual(search.local_path(Path(path).as_uri()), path)
        self.assertIsNone(search.local_path('file://remote/share/file'))
        self.assertIsNone(search.local_path('https://example.com/file'))
        self.assertEqual(search.literal_fts('hello OR "world"*'),
                         '"hello*" AND "OR*" AND "world*"')
        self.assertEqual(search.literal_fts('"*'), '')

    def test_ranked_names_precede_content_deduplicated_missing_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / 'report.txt'
            second = Path(directory) / 'other.txt'
            folder = Path(directory) / 'report folder'
            first.touch()
            second.touch()
            folder.mkdir()
            missing = Path(directory) / 'missing.txt'
            with patch.object(search.Tracker.SparqlConnection, 'bus_new'), \
                 patch.object(search, 'read_query', side_effect=[
                     [(first.as_uri(), first.name), (folder.as_uri(), folder.name),
                      (missing.as_uri(), missing.name)],
                     [(first.as_uri(),), (second.as_uri(),)]
                 ]):
                reply = search.search('report', 'contents')
            self.assertEqual([r['path'] for r in reply['results']],
                             [str(first), str(folder), str(second)])
            self.assertTrue(reply['results'][1]['isFolder'])
            self.assertFalse(reply['results'][0]['contentMatch'])
            self.assertTrue(reply['results'][2]['contentMatch'])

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

    def test_query_input_is_bound_not_interpolated(self):
        query = search.name_query(['"; DROP ALL; #'])
        self.assertNotIn('DROP', query)
        self.assertIn('~word0', query)


if __name__ == '__main__':
    unittest.main()
