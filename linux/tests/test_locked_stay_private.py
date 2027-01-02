"""Gesperrte Notizen bleiben privat, wenn ihr Ordner geteilt wird (Karte d614aaa6).
Echter Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_locked_stay_private.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_rejected import person, push, text  # noqa: E402

LOCKED = {"enc": {"n": "bg==", "c": "Yw=="}, "title": "Geheimer Titel"}


def start(first, second):
    a, b = person(first), person(second)
    a.pull_once()
    folder = a.put("folder", {"name": "Reise"}, notify=False)["id"]
    sub = a.put("folder", {"name": "Unter", "parent": folder}, notify=False)["id"]
    locked = [a.put("note", dict(LOCKED, folder=f), notify=False)["id"] for f in (folder, sub)]
    a.put("note", dict(text("Offen"), folder=folder), notify=False)
    push(a)
    return a, b, folder, locked


def see(b):
    b.pull_once()
    return [n["data"].get("title") for n in b.objects("note") if n["data"].get("enc")], len(b.objects("note"))


def test_share_folder():
    a, b, folder, locked = start("a1", "b1")
    c = person("c1")
    a.pull_once()
    assert a.locked_inside(folder) == 2
    a.set_sharing(folder, [b.user_id])
    push(a)
    assert see(b) == ([], 1)
    # One more person, then one fewer (new key).
    a.set_sharing(folder, [b.user_id, c.user_id])
    push(a)
    assert see(c) == ([], 1) and see(b) == ([], 1)
    a.set_sharing(folder, [b.user_id])
    push(a)
    assert see(b) == ([], 1) and see(c) == ([], 0)
    # Still there and in place for me.
    assert all(a.get(n)["share"] is None and a.get(n)["data"]["enc"] == LOCKED["enc"] for n in locked)
    assert a.get(locked[0])["data"]["folder"] == folder


def test_move_into_shared():
    a, b, folder, _locked = start("a2", "b2")
    trip = a.put("folder", {"name": "Gemeinsam"}, notify=False)["id"]
    a.set_sharing(trip, [b.user_id])
    a.move_to_folder(folder, trip)
    push(a)
    assert see(b) == ([], 1)


def test_locked_note_itself():
    a, b, _folder, locked = start("a3", "b3")
    try:
        a.set_sharing(locked[0], [b.user_id])
        raise AssertionError("gesperrte Notiz geteilt")
    except ValueError:
        pass


def test_shared_by_an_older_version():
    a, b, folder, locked = start("a4", "b4")
    a.set_sharing(folder, [b.user_id])
    share = a.get(folder)["share"]
    a.put("note", a.get(locked[0])["data"], share, locked[0], notify=False)   # what older versions did
    push(a)
    assert see(b)[0] == ["Geheimer Titel"]
    a.follow_moved_shares()
    push(a)
    assert see(b) == ([], 1)


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(name, "gut")
