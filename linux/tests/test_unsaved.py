"""Cards ee3831b2 and cd9286bf: a full disk is said, and it is saved as soon as there is room without another change; what the server answers
is not lost over it; how much is only here is known before signing out."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

SCRATCH = tempfile.mkdtemp(prefix="linotes-test-")
os.environ.update(XDG_DATA_HOME=SCRATCH, XDG_CONFIG_HOME=SCRATCH, XDG_CACHE_HOME=SCRATCH, XDG_RUNTIME_DIR=SCRATCH)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gi.repository import GLib  # noqa: E402

from linotes import sync as sync_module  # noqa: E402

engine = sync_module.SyncEngine()
told = []
engine.unsaved_listeners.append(lambda: told.append(engine.unsaved))


def until(what, seconds=8):
    end = time.time() + seconds
    while not what() and time.time() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.01)
    return what()


def on_disk():
    return [change["id"] for change in json.loads(Path(engine.path).read_text())["pending"]]


def change(name):
    with engine.lock:
        engine.state["pending"].append({"id": name, "data": "x"})
    engine.save_soon()


change("vorher")
assert until(lambda: engine.path.exists() and on_disk() == ["vorher"]) and told == []
real = os.fsync


def full(_fd):
    raise OSError(28, "No space left on device")


sync_module.os.fsync = full
try:
    change("voll")
    assert until(lambda: told == [True]) and on_disk() == ["vorher"] and engine.unsaved
    assert not list(Path(engine.path).parent.glob("*.tmp"))
    assert engine.save_or_tell(0.3) is False and told == [True]          # said once, not every time
finally:
    sync_module.os.fsync = real
assert until(lambda: told == [True, False]) and on_disk() == ["vorher", "voll"] and not engine.unsaved          # by itself
assert engine.unsent() == 2
engine.state["user"] = {"id": 1, "name": "Erika", "username": "erika"}          # without a server everything belongs here
assert engine.is_local and engine.unsent() == 0
print("ok – voller Speicher wird gesagt und nachgeholt")
