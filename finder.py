"""Persistent search worker. Commands and replies are newline-delimited JSON."""
import asyncio
import heapq
import json
import os
from pathlib import Path
import sys
import time

LIMIT = 100


def row(path, folder=False, content=False):
    return dict(path=path, name=os.path.basename(path), parentPath=os.path.dirname(path),
                isFolder=folder, contentMatch=content)


def fuzzy_penalty(name, terms):
    """Match each term in order within itself, preferring close letters."""
    penalty = 0
    for term in terms:
        start = name.find(term[0])
        if start < 0:
            return None
        end = start
        for char in term[1:]:
            end = name.find(char, end + 1)
            if end < 0:
                return None
        penalty += end - start + 1 - len(term)
        if start and name[start - 1].isalnum():
            penalty += 2
    return penalty


def names(entries, text):
    whole = text.casefold()
    terms = whole.split()
    first, last = terms[0][0], terms[0][-1]
    single = len(terms) == 1

    def matches():
        for name, path, folder in entries:
            # Reject impossible subsequences before scoring every filename.
            if first not in name or last not in name:
                continue
            if whole in name or (not single and all(term in name for term in terms)):
                rank = 0 if name == whole else 1 if name.startswith(whole) else 2
                yield rank, len(name), name, path, folder
            else:
                penalty = fuzzy_penalty(name, terms)
                if penalty is not None:
                    yield 3 + penalty, len(name), name, path, folder
    best = heapq.nsmallest(LIMIT + 1, matches())
    return [row(path, folder) for _, _, _, path, folder in best[:LIMIT]], len(best) > LIMIT


class Finder:
    def __init__(self, root, emit):
        self.root = root
        self.emit = emit
        self.entries = []
        self.hidden = False
        self.initialized = False
        self.refresh_task = None
        self.content_task = None
        self.query = None

    async def refresh(self):
        fresh = []
        if not self.initialized:
            self.entries = fresh
        directories = [self.root]
        last_update = time.monotonic()
        visited = 0
        while directories:
            directory = directories.pop()
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        visited += 1
                        if visited % 256 == 0:
                            await asyncio.sleep(0)
                            if not self.initialized and time.monotonic() - last_update > 0.25:
                                self.publish_names()
                                last_update = time.monotonic()
                        if not self.hidden and entry.name.startswith("."):
                            continue
                        try:
                            folder = entry.is_dir(follow_symlinks=False)
                            if folder:
                                directories.append(entry.path)
                            elif not entry.is_file(follow_symlinks=False):
                                continue
                            fresh.append((entry.name.casefold(), entry.path, folder))
                        except OSError:
                            continue
            except OSError:
                continue
        self.entries = fresh
        self.initialized = True
        self.refresh_task = None
        self.publish_names()

    def publish_names(self):
        if not self.query:
            return
        generation, text, contents = self.query
        rows, more = names(self.entries, text)
        scan = contents and len(rows) < LIMIT and self.refresh_task is None
        self.emit(dict(id=generation, results=rows, more=more,
                       scanning=bool(self.refresh_task or scan)))
        if scan:
            self.content_task = asyncio.create_task(self.content(generation, text, rows))

    async def content(self, generation, text, rows):
        known = {r["path"] for r in rows}
        command = ["rg", "--no-config", "--no-ignore", "--fixed-strings", "--ignore-case",
                   *(["--hidden"] if self.hidden else []),
                   "--files-with-matches", "--null", "--no-messages",
                   "--iglob", "!*.{pdf,doc,docx,xls,xlsx,ppt,pptx,odt,ods,odp}", "--", text, "."]
        proc = None
        more = False
        error = ""
        try:
            proc = await asyncio.create_subprocess_exec(*command, cwd=self.root,
                                                       stdout=asyncio.subprocess.PIPE)
            while True:
                try:
                    raw = await proc.stdout.readuntil(b"\0")
                except asyncio.IncompleteReadError:
                    break
                path = os.path.normpath(os.path.join(self.root, os.fsdecode(raw[:-1])))
                if path in known:
                    continue
                if len(known) == LIMIT:
                    more = True
                    break
                known.add(path)
                self.emit(dict(id=generation, results=[row(path, content=True)],
                               append=True, scanning=True))
            if not more and await proc.wait() not in (0, 1):
                error = "Some files could not be searched."
        except OSError as exc:
            error = str(exc)
        finally:
            if proc and proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.communicate()
        self.emit(dict(id=generation, results=[], append=True, more=more, error=error))

    async def cancel(self):
        self.query = None
        if self.content_task:
            self.content_task.cancel()
            await asyncio.gather(self.content_task, return_exceptions=True)
            self.content_task = None

    async def command(self, message):
        await self.cancel()
        if message["op"] == "cancel":
            return
        hidden = message.get("hidden", False)
        switched = hidden != self.hidden
        if switched:
            # A snapshot includes descendants of hidden folders too. Never
            # publish it for a different visibility mode, even while scanning.
            if self.refresh_task:
                self.refresh_task.cancel()
                await asyncio.gather(self.refresh_task, return_exceptions=True)
                self.refresh_task = None
            self.hidden = hidden
            self.entries = []
            self.initialized = False
        if (switched or message["op"] == "refresh") and self.refresh_task is None:
            self.refresh_task = asyncio.create_task(self.refresh())
        if message["op"] == "query" and message["text"].strip():
            self.query = (message["id"], message["text"].strip(), message["contents"])
            self.publish_names()


async def serve():
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await asyncio.get_running_loop().connect_read_pipe(lambda: protocol, sys.stdin)
    finder = Finder(str(Path.home()), lambda reply: print(json.dumps(reply), flush=True))
    try:
        while line := await reader.readline():
            await finder.command(json.loads(line))
    finally:
        await finder.cancel()


if __name__ == "__main__":
    asyncio.run(serve())
