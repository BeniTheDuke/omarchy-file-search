import asyncio
from pathlib import Path
import tempfile
import unittest

from finder import Finder


class FinderTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_fuzzy_search_preserves_literal_priority_and_letter_order(self):
        replies = []
        finder = Finder("/tmp", replies.append)
        finder.entries = [(name.casefold(), "/tmp/" + name, name == "FileSearch")
                          for name in ("FileSearch", "Fsr", "FastRun", "Frost", "Fs-r")]
        await finder.command(dict(op="query", id=1, text="FSr", contents=False))
        rows = replies[-1]["results"]
        self.assertEqual([r["name"] for r in rows], ["Fsr", "Fs-r", "FastRun", "FileSearch"])
        self.assertTrue(rows[-1]["isFolder"])

    async def test_hidden_toggle_applies_to_names_and_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".secret").mkdir()
            (root / ".secret" / "visible.txt").write_text("needle")
            (root / ".needle").touch()
            (root / "needle.txt").touch()
            replies = []
            finder = Finder(directory, replies.append)
            for generation, hidden in enumerate((False, True, False)):
                replies.clear()
                await finder.command(dict(op="refresh", hidden=hidden))
                await finder.command(dict(op="query", id=generation, text="needle",
                                          contents=True, hidden=hidden))
                await finder.refresh_task
                await asyncio.wait_for(finder.content_task, 5)
                found = {r["name"] for batch in replies for r in batch["results"]}
                expected = {"needle.txt"}
                if hidden:
                    expected.update({".needle", "visible.txt"})
                self.assertEqual(found, expected)
                await finder.command(dict(op="query", id=generation, text="secret",
                                          contents=False, hidden=hidden))
                self.assertEqual([r["name"] for r in replies[-1]["results"]],
                                 [".secret"] if hidden else [])

    async def test_reopen_uses_snapshot_then_publishes_rename(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / "Annual report.txt"
            old.touch()
            replies = []
            finder = Finder(directory, replies.append)
            await finder.command({"op": "refresh"})
            await finder.refresh_task
            await finder.command({"op": "cancel"})
            old.rename(root / "Annual report final.txt")
            await finder.command({"op": "refresh"})
            await finder.command(dict(op="query", text="report ANNUAL", id=2, contents=False))
            self.assertEqual(replies[-1]["results"][0]["name"], old.name)
            await finder.refresh_task
            self.assertEqual([r["name"] for r in replies[-1]["results"]], ["Annual report final.txt"])

    async def test_contents_match_literal_in_ignored_files_and_keep_names_first(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("Plan[1].txt", "Notes.md", ".private", "test.PDF"):
                (root / name).write_text("PLAN[1]")
            (root / ".gitignore").write_text("Notes.md")
            (root / "link").symlink_to(root, target_is_directory=True)
            replies = []
            finder = Finder(directory, replies.append)
            await finder.command({"op": "refresh"})
            await finder.refresh_task
            await finder.command(dict(op="query", text="plan[1]", id=1, contents=True))
            await asyncio.wait_for(finder.content_task, 5)
            rows = [row for batch in replies for row in batch["results"]]
            self.assertEqual([(r["name"], r["contentMatch"]) for r in rows],
                             [("Plan[1].txt", False), ("Notes.md", True)])
