"""LocalSearch bridge. One request per process; stdout is a single JSON reply."""
import heapq
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import unquote, urlsplit

import gi
gi.require_version("Tracker", "3.0")
from gi.repository import Gio, GLib, Tracker

LIMIT = 100


def local_path(uri):
    parsed = urlsplit(uri)
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
        return None
    return unquote(parsed.path)


def literal_fts(text):
    # User punctuation must not become FTS operators. Quote each word and
    # join them explicitly; prefixes permit searching as the user types.
    words = re.findall(r"[^\W_]+", text, re.UNICODE)
    # Tracker's FTS parser expects the prefix marker inside the quotes.
    return " AND ".join('"' + word + '*"' for word in words)


def name_query(terms):
    filters = " && ".join(
        f"CONTAINS(LCASE(?name), ~word{i})" for i in range(len(terms))
    )
    return """
        SELECT DISTINCT ?url ?name WHERE {
          GRAPH tracker:FileSystem {
            ?file a nfo:FileDataObject ; nie:url ?url ; nfo:fileName ?name .
            FILTER(%s)
          }
        }
        ORDER BY ASC(IF(LCASE(?name) = ~whole, 0,
                     IF(STRSTARTS(LCASE(?name), ~whole), 1, 2)))
                 ASC(STRLEN(?name)) ASC(LCASE(?name)) ASC(?url)
        LIMIT 501
    """ % filters


def read_query(connection, query, params, cancellable):
    statement = connection.query_statement(query, cancellable)
    for key, value in params.items():
        statement.bind_string(key, value)
    cursor = statement.execute(cancellable)
    rows = []
    try:
        while cursor.next(cancellable):
            rows.append([cursor.get_string(i)[0] for i in range(cursor.get_n_columns())])
    finally:
        cursor.close()
    return rows


def search(text, mode):
    text = text.strip()
    if not text:
        return {"results": [], "more": False}
    cancellable = Gio.Cancellable()
    timeout = threading.Timer(10, cancellable.cancel)
    timeout.daemon = True
    timeout.start()
    connection = None
    try:
        connection = Tracker.SparqlConnection.bus_new(
            "org.freedesktop.LocalSearch3", None, None
        )
        terms = text.lower().split()
        params = {f"word{i}": word for i, word in enumerate(terms)}
        params["whole"] = text.lower()
        names = read_query(connection, name_query(terms), params, cancellable)
        results, seen = [], set()

        def append(uri, name, content_match):
            path = local_path(uri)
            if not path or path in seen or not os.path.exists(path):
                return
            seen.add(path)
            results.append({
                "path": path, "name": name or os.path.basename(path),
                "parentPath": os.path.dirname(path),
                "isFolder": os.path.isdir(path), "contentMatch": content_match,
            })

        for uri, name in names:
            append(uri, name, False)
            if len(results) > LIMIT:
                break
        more = len(results) > LIMIT or len(names) == 501
        fts = literal_fts(text)
        if mode == "contents" and fts and len(results) <= LIMIT:
            matches = read_query(connection, """
                SELECT DISTINCT ?url WHERE {
                    ?doc fts:match ~term ; nie:isStoredAs/nie:url ?url .
                }
                ORDER BY ASC(?url)
                LIMIT 501
            """, {"term": fts}, cancellable)
            for (uri,) in matches:
                append(uri, None, True)
                if len(results) > LIMIT:
                    break
            more = more or len(results) > LIMIT or len(matches) == 501
        return {"results": results[:LIMIT], "more": more}
    finally:
        timeout.cancel()
        if connection:
            connection.close()


def scan_names(text, excluded=(), root=None, limit=LIMIT):
    """Return the best visible name matches from a direct walk of the home directory."""
    whole = text.strip().casefold()
    terms = whole.split()
    if not terms:
        return {"results": [], "more": False}
    known = set(excluded)

    def candidates():
        directories = [os.path.abspath(root or Path.home())]
        while directories:
            directory = directories.pop()
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if entry.name.startswith("."):
                            continue
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                directories.append(entry.path)
                            name = entry.name.casefold()
                            if entry.path in known or not all(term in name for term in terms):
                                continue
                            folder = entry.is_dir()
                            if not folder and not entry.is_file():
                                continue
                        except OSError:
                            continue
                        rank = 0 if name == whole else 1 if name.startswith(whole) else 2
                        yield (rank, len(name), name, entry.path, folder)
            except OSError:
                continue

    best = heapq.nsmallest(limit + 1, candidates())
    rows = [{"path": path, "name": os.path.basename(path), "parentPath": os.path.dirname(path),
             "isFolder": folder, "contentMatch": False} for _, _, _, path, folder in best[:limit]]
    return {"results": rows, "more": len(best) > limit}


def lookup(text, mode):
    try:
        indexed = search(text, mode)
    except Exception as error:
        indexed = {"results": [], "error": str(error)}
    known = {row["path"] for row in indexed["results"]}
    remaining = LIMIT - len(known)
    scan = bool(text.strip()) and remaining > 0
    yield {**indexed, "scanning": scan}
    if scan:
        yield scan_names(text, known, limit=remaining)


def windows():
    result = subprocess.run(["hyprctl", "clients", "-j"], check=True,
                            capture_output=True, text=True, timeout=2)
    return json.loads(result.stdout)


def reveal_window(clients, previous, pid, parent_name):
    candidates = [w for w in clients if w.get("pid") == pid and w.get("mapped")]
    old = {w["address"]: w for w in previous}
    changed = [w for w in candidates if w["address"] not in old
               or w.get("title") != old[w["address"]].get("title")]
    matching = [w for w in candidates if w.get("title") == parent_name]
    choices = changed or matching or (candidates if len(candidates) == 1 else [])
    return min(choices, key=lambda w: w.get("focusHistoryID", 999)) if choices else None


def focus_revealed_folder(bus, path, previous):
    # ShowItems navigates/selects, but does not reliably activate its window
    # on Hyprland. Resolve the actual D-Bus owner's PID, not an arbitrary
    # window with a file-manager-like title.
    pid = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                        "org.freedesktop.DBus", "GetConnectionUnixProcessID",
                        GLib.Variant("(s)", ("org.freedesktop.FileManager1",)),
                        GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE,
                        2000, None).unpack()[0]
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        target = reveal_window(windows(), previous, pid, Path(path).parent.name)
        if target:
            address = target["address"]
            if not re.fullmatch(r"0x[0-9a-fA-F]+", address):
                raise ValueError("Invalid file-manager window address")
            lua = 'hl.dsp.focus({ window = "address:' + address + '" })'
            subprocess.run(["hyprctl", "dispatch", lua], check=True,
                           capture_output=True, timeout=2)
            return
        time.sleep(0.05)
    raise RuntimeError("Folder opened, but its window could not be focused. Please try again.")


def run_launcher(command, timeout=10):
    # GUI applications can inherit gio's output descriptors and keep them
    # open long after gio exits. Pipes would make communicate() wait for the
    # application and report a false timeout. A regular file preserves launch
    # diagnostics without tying completion to the application's lifetime.
    with tempfile.TemporaryFile() as errors:
        try:
            subprocess.run(command, check=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=errors)
        except subprocess.CalledProcessError as error:
            errors.seek(0)
            error.stderr = errors.read(4096)
            raise


def act(action, path):
    if not os.path.isabs(path) or not os.path.exists(path):
        raise ValueError("This item no longer exists. Search again to refresh the results.")
    if action == "copy":
        subprocess.run(["wl-copy", "--type", "text/plain;charset=utf-8"],
                       input=path.encode(), check=True, timeout=10, capture_output=True)
        return {"ok": True, "message": "Path copied"}
    uri = Path(path).as_uri()
    if action == "reveal":
        previous = windows()
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call_sync("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                          "org.freedesktop.FileManager1", "ShowItems",
                          GLib.Variant("(ass)", ([uri], "")), None,
                          Gio.DBusCallFlags.NONE, 5000, None)
        except GLib.Error:
            uri = Path(path).parent.as_uri()
        else:
            focus_revealed_folder(bus, path, previous)
            return {"ok": True}
    elif action != "open":
        raise ValueError("Unknown action")
    run_launcher(["gio", "open", uri])
    return {"ok": True}


def main():
    try:
        if sys.argv[1] == "lookup":
            for batch in lookup(sys.argv[2], sys.argv[3]):
                print(json.dumps(batch), flush=True)
            return
        if sys.argv[1] == "search":
            reply = search(sys.argv[2], sys.argv[3])
        else:
            reply = act(sys.argv[1], sys.argv[2])
    except Exception as error:
        message = str(error)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            message = error.stderr.decode(errors="replace").strip()
        reply = {"error": message or "LocalSearch is unavailable. Try again shortly."}
    print(json.dumps(reply, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
