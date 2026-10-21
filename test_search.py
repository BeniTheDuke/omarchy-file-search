import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import search


class SearchTests(unittest.TestCase):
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
