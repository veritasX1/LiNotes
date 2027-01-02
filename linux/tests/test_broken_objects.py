"""Ein kaputtes Objekt hält die anderen Notizen nicht auf (Karte 4d037c81). Ohne Fenster und ohne Server, erfundene Notizen:
python3 tests/test_broken_objects.py"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="linotes-kaputt-")
atexit.register(shutil.rmtree, TMP, True)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
    os.environ[name] = tempfile.mkdtemp(dir=TMP)

from linotes import e2e, sync  # noqa: E402

kept = {}          # never the keyring of whoever runs this
sync.store_credentials = lambda server, user, token, secret: kept.__setitem__((server, user), (token, secret))
sync.load_credentials = lambda server, user: kept.get((server, user), (None, None))
sync.clear_credentials = lambda *_: None


def engine():
    e = sync.SyncEngine()
    e.path = Path(tempfile.mkdtemp(dir=TMP)) / "s.json"
    e.start_local("Erika")
    for n in (1, 2):
        e.put("note", {"body": [{"x": f"Notiz {n}"}]}, object_id=f"n{n}", notify=False)
    return e


def put_broken(e, data, kind="note"):
    e.state["remote"]["kaputt"] = {"id": "kaputt", "kind": kind, "share": None, "owner": e.user_id, "deleted": False, "version": 1,
                                   "updated": 0, "updated_by": e.user_id, "data": data}


def the_others_open(what, data, kind="note"):
    e = engine()
    seal = lambda value, part: e2e.seal(e.key_for(None), value, f"kaputt|{part}")
    put_broken(e, data(seal), kind)
    for how, again in (("Neustart", e.restore), ("alles neu", e.rebuild), ("nur dieses", lambda: e.rebuild(["kaputt"]))):
        again()
        assert {"n1", "n2"} <= {o["id"] for o in e.objects("note")}, (what, how)
        assert e.get("kaputt") is None, (what, how, e.get("kaputt"))
    assert "kaputt" in e.state["remote"], what          # not shown, not thrown away


def test_contents_that_are_none():
    for wrong in ("x", "", [1, 2], [], None, 7, True, 1.5):
        the_others_open(("m", wrong), lambda seal, w=wrong: {"m": seal(w, "m")})
        the_others_open(("m mit b", wrong), lambda seal, w=wrong: {"m": seal(w, "m"), "b": seal({"body": []}, "b")})
        the_others_open(("b", wrong), lambda seal, w=wrong: {"m": seal({"title": "x"}, "m"), "b": seal(w, "b")})


def test_not_even_sealed():
    for wrong in ("x", [1], 7, {"m": 7}, {"m": ""}, {"m": []}, {"m": {"n": "!", "c": "!"}}, {"m": {"n": 1, "c": 2}}, {"m": {}}):
        the_others_open(("Daten", wrong), lambda seal, w=wrong: w)
        the_others_open(("Freigabe", wrong), lambda seal, w=wrong: w, kind="share")
    for keys in ("x", [1], 7, None):
        the_others_open(("Schlüssel", keys), lambda seal, k=keys: {"keys": k}, kind="share")


def test_a_share_that_holds_none():
    """Its key opens, what is in it is no object."""
    for wrong in ("x", [1], None, 7):
        e = engine()
        key = e2e.new_key()
        put_broken(e, {"keys": {str(e.user_id): e2e.wrap_key(key, e.identity.public, "kaputt")}, "m": e2e.seal(key, wrong, "kaputt|m")}, "share")
        e.restore()
        assert {"n1", "n2"} <= {o["id"] for o in e.objects("note")} and e.get("kaputt") is None, wrong


def test_a_good_one_opens():
    e = engine()
    key = e.key_for(None)
    put_broken(e, {"m": e2e.seal(key, {"title": "x"}, "kaputt|m"), "b": e2e.seal(key, {"body": [{"x": "y"}]}, "kaputt|b")})
    e.restore()
    assert e.get("kaputt")["data"] == {"title": "x", "body": [{"x": "y"}]}


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
