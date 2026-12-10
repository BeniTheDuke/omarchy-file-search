"""File actions used by the Omarchy search overlay."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from gi.repository import Gio, GLib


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
        reply = act(sys.argv[1], sys.argv[2])
    except Exception as error:
        message = str(error)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            message = error.stderr.decode(errors="replace").strip()
        reply = {"error": message or "File action failed."}
    print(json.dumps(reply, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
