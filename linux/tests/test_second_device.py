"""Ein Gerät hat eine gesperrte Notiz offen, während ein anderes das Notizen-Passwort ändert (Karte 2ab6d7bd): Nichts geht verloren, auf keinem
der beiden. Echter Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_second_device.py"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_change_vault import person, push, start  # noqa: E402

from linotes import activity, vault, window  # noqa: E402

Window = window.LiNotesWindow
later = []
window.GLib = SimpleNamespace(idle_add=lambda call, *_a: later.append(call))
activity.remember = lambda *_a, **_k: None


class Place:
    """The window without its widgets: the real functions for the notes, everything to be seen does nothing."""
    REAL = ("store_note", "keep_typed", "combine_blocks", "note_body", "open_locked", "vault_object", "lock_outdated")

    def __init__(self, sync, key, note):
        self.sync, self.vault_key, self.current_note, self.key_before = sync, key, note, key
        self.changing_vault, self.typed_copies, self.note_windows, self.looks, self.told = False, {}, [], [], []

    def toast(self, text, _seconds=3):
        self.told.append(text)

    def lock_all(self):
        self.vault_key = None

    def tell_copies(self):
        self.sync.kept_copies.clear()

    def __getattr__(self, name):
        if name in self.REAL:
            return lambda *a, **k: getattr(Window, name)(self, *a, **k)
        return lambda *_a, **_k: None


def lines(*texts):
    return [{"t": "p", "x": text} for text in texts]


def texts(engine, password):
    data = engine.get(f"vault-{engine.user_id}")["data"]
    key = vault.unlock(data, password)
    return [[b["x"] for b in vault.open_any(key, n["data"]["enc"], data)["body"]] for n in engine.objects("note")]


def change_as_before(engine, old, new):
    """What LiNotes did up to 2.6: the keys from before are not handed on."""
    data, key = vault.create_vault(new, "")
    old = vault.unlock(engine.get(f"vault-{engine.user_id}")["data"], old)
    for note in engine.objects("note"):
        engine.put("note", dict(note["data"], enc=vault.seal(key, vault.open_box(old, note["data"]["enc"]))), None, note["id"], notify=False)
    engine.put("vault", data, None, f"vault-{engine.user_id}", notify=False)


def both(name, change=lambda engine, old, new: engine.change_vault(old, new)):
    a, key, notes = start(name)
    b = person(name)
    b.pull_once()
    place = Place(b, key, notes[0])
    opened = place.note_body(b.get(notes[0]))
    a.put("note", dict(a.get(notes[0])["data"], enc=vault.seal(key, {"body": opened + lines("Zeile von A")})), None, notes[0], notify=False)
    push(a)
    change(a, "alt", "neu")
    push(a)
    later.clear()
    return a, b, place, notes[0], opened


def test_typed_after_the_change():
    a, b, place, note, opened = both("qa")
    b.pull_once()
    place.store_note(note, opened + lines("Zeile"), None, opened)
    place.store_note(note, opened + lines("Zeile von B"), None, opened + lines("Zeile"))
    while later:
        later.pop(0)()
    assert place.vault_key is None and len(place.told) == 1, place.told
    push(b)
    a.pull_once()
    found = texts(a, "neu")
    assert len(found) == 4, found                          # one copy, however much was typed
    assert ["Eins", "Zeile von A"] in found and ["Eins", "Zeile von B"] in found, found


def test_changed_by_an_older_linotes():
    """Its new password does not open the copy: the key stays here until the new password is entered, also over a restart."""
    for restarted in (False, True):
        a, b, place, note, opened = both(f"qd{restarted}", change_as_before)
        b.pull_once()
        place.store_note(note, opened + lines("Zeile von B"), None, opened)
        while later:
            later.pop(0)()
        assert place.vault_key is None and len(b.spares()) == 1
        # What is kept opens the copy and nothing else, and it is not the key from before.
        kept = b.spare_key()
        assert kept != place.key_before
        for note in b.objects("note"):
            try:
                vault.open_box(kept, note["data"]["enc"])
                raise AssertionError("öffnet eine Notiz")
            except vault.InvalidTag:
                pass
        b.save()
        if restarted:
            b.spare, b.sealed_here, b.state = None, set(), b.read_state(b.path)
        push(b)
        assert b.unsent() == 1, "nur hier zu öffnen"
        b.seal_anew(vault.unlock(b.get(f"vault-{b.user_id}")["data"], "neu"))
        assert not b.state["spare"] and b.spare_key() is None
        push(b)
        a.pull_once()
        data = a.get(f"vault-{a.user_id}")["data"]
        key = vault.unlock(data, "neu")
        found = [[x["x"] for x in vault.open_box(key, n["data"]["enc"])["body"]] for n in a.objects("note")]      # the older one as well
        assert ["Eins", "Zeile von A"] in found and ["Eins", "Zeile von B"] in found, found


def test_note_the_other_device_never_saw():
    """B wrote it, sent it and was started again; A, an older LiNotes, had not fetched it yet when it changed the password."""
    a, _key, _notes = start("qf")
    b = person("qf")
    b.pull_once()
    key = vault.unlock(b.get(f"vault-{b.user_id}")["data"], "alt")
    written = b.put("note", {"enc": vault.seal(key, {"body": lines("Ungesehen")}), "title": "Ungesehen"}, notify=False)["id"]
    push(b)
    b.sealed_here = set()
    change_as_before(a, "alt", "neu")
    push(a)
    b.pull_once()
    place = Place(b, key, None)
    place.lock_outdated()
    assert place.vault_key is None and written in b.spares(), b.spares()
    b.pull_once()
    b.seal_anew(vault.unlock(b.get(f"vault-{b.user_id}")["data"], "neu"))
    assert not b.state["spare"] and b.spare_key() is None
    push(b)
    a.pull_once()
    assert sorted(t[0] for t in texts(a, "neu")) == ["Drei", "Eins", "Ungesehen", "Zwei"]


def test_signing_out_leaves_no_key():
    a, b, place, note, opened = both("qe", change_as_before)
    b.pull_once()
    place.store_note(note, opened + lines("Zeile von B"), None, opened)
    assert b.spare_key() is not None
    b.sign_out()
    assert b.spare_key() is None and not b.state["spare"]


def test_nothing_typed_leaves_no_copy():
    _a, b, place, note, opened = both("qb")
    b.pull_once()
    place.store_note(note, opened, None, opened)
    assert len(b.objects("note")) == 3
    place.lock_outdated()
    assert place.vault_key is None and len(place.told) == 1


def test_own_change_does_not_lock():
    a, _key, _notes = start("qc")
    new_key, _count = a.change_vault("alt", "neu")
    place = Place(a, new_key, None)
    place.lock_outdated()
    assert place.vault_key == new_key and not place.told


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print(f"{name}: ok")
