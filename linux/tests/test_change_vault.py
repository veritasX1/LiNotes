"""Notizen-Passwort ändern (Karte 21bc1cb8): Keine gesperrte Notiz wird unlesbar, wenn eine beschädigt ist, das Übertragen mittendrin endet oder
ein anderes Gerät noch mit dem alten Schlüssel schreibt. Echter Server im selben Prozess, kein Netz, kein Fenster:
python3 tests/test_change_vault.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_rejected import engine, push, register  # noqa: E402

from linotes import vault  # noqa: E402
from linotes.api import OfflineError  # noqa: E402
from linotes.sync import LockedDamaged  # noqa: E402


ACCOUNTS = {}


def person(name):
    """A device of this person; called again: one more device of the same person."""
    first = name not in ACCOUNTS
    if first:
        ACCOUNTS[name] = register(name)
    made = engine(name if first else name + "-zwei")
    made.sign_in("http://test", *ACCOUNTS[name])
    return made


def body(text):
    return {"body": [{"t": "p", "x": text}]}


def start(name, password="alt"):
    """Three locked notes, on the server as well."""
    a = person(name)
    a.pull_once()
    data, key = vault.create_vault(password, "Hund")
    a.put("vault", data, None, f"vault-{a.user_id}", notify=False)
    notes = [a.put("note", {"enc": vault.seal(key, body(t)), "title": t}, notify=False)["id"] for t in ("Eins", "Zwei", "Drei")]
    push(a)
    return a, key, notes


def readable(engine, password):
    """The locked notes this password opens there."""
    data = engine.get(f"vault-{engine.user_id}")["data"]
    key = vault.unlock(data, password)
    found = []
    for note in engine.objects("note"):
        try:
            found.append(vault.open_any(key, note["data"]["enc"], data)["body"][0]["x"])
        except Exception:
            pass
    return sorted(found)


def wrong(engine, password):
    try:
        vault.unlock(engine.get(f"vault-{engine.user_id}")["data"], password)
    except vault.WrongPassword:
        return True
    return False


def test_damaged_one_changes_nothing():
    a, key, notes = start("pa")
    box = a.get(notes[1])["data"]["enc"]
    a.put("note", {"enc": dict(box, c=("B" if box["c"][0] != "B" else "C") + box["c"][1:]), "title": "Zwei"}, None, notes[1], notify=False)
    push(a)
    before = [a.get(n)["data"] for n in notes]
    try:
        a.change_vault("alt", "neu")
        raise AssertionError("muss scheitern")
    except LockedDamaged as error:
        assert error.note["id"] == notes[1]
    assert [a.get(n)["data"] for n in notes] == before and not a.state["pending"]
    assert readable(a, "alt") == ["Drei", "Eins"] and wrong(a, "neu")


def test_all_with_the_new_one():
    a, key, _notes = start("pb")
    new_key, count = a.change_vault("alt", "neu", "Katze")
    assert count == 3 and readable(a, "neu") == ["Drei", "Eins", "Zwei"] and wrong(a, "alt")
    data = a.get(f"vault-{a.user_id}")["data"]
    assert data["hint"] == "Katze" and vault.unlock(data, "neu") == new_key
    # none of them needs the old key any more; and a second change keeps both
    assert all(vault.open_box(new_key, n["data"]["enc"]) for n in a.objects("note"))
    third, _count = a.change_vault("neu", "drei")
    assert vault.former(a.get(f"vault-{a.user_id}")["data"], third) == [new_key, key]


def test_ended_while_sending():
    for sent in range(5):
        a, key, _notes = start(f"pc{sent}")
        other = person(f"pc{sent}")          # the other device of the same person, signed in anew
        a.change_vault("alt", "neu")
        assert [c["kind"] for c in a.state["pending"]] == ["vault", "note", "note", "note"], "the password goes first"
        del a.state["pending"][sent:]                 # the rest never leaves this computer
        if sent:
            push(a)
        other.pull_once()
        assert readable(other, "neu" if sent else "alt") == ["Drei", "Eins", "Zwei"], sent


def test_two_devices_one_after_the_other():
    """The second one did not know of the first change: it asks the server first, and then its password is wrong."""
    a, _key, _notes = start("pe")
    b = person("pe")
    b.pull_once()
    a.change_vault("alt", "neu")
    push(a)
    try:
        b.change_vault("alt", "anders")
        raise AssertionError("muss scheitern")
    except vault.WrongPassword:
        pass
    assert readable(b, "neu") == ["Drei", "Eins", "Zwei"] and not b.state["pending"]


def test_without_a_connection_nothing_changes():
    a, _key, _notes = start("pf")

    class Gone:
        def __getattr__(self, _name):
            def call(*_args, **_kwargs):
                raise OfflineError("weg")
            return call
    a.api = Gone()
    try:
        a.change_vault("alt", "neu")
        raise AssertionError("muss scheitern")
    except OfflineError:
        pass
    assert readable(a, "alt") == ["Drei", "Eins", "Zwei"] and not a.state["pending"]


def test_the_other_device_was_offline():
    a, key, notes = start("pd")
    b = person("pd")
    b.pull_once()
    a.change_vault("alt", "neu")
    push(a)
    b.put("note", {"enc": vault.seal(key, body("Zwei, weitergeschrieben")), "title": "Zwei"}, None, notes[1], notify=False)
    push(b)
    b.pull_once()
    a.pull_once()
    for engine in (a, b):
        found = readable(engine, "neu")
        assert "Zwei, weitergeschrieben" in found and {"Eins", "Drei"} <= set(found) and len(found) == len(engine.objects("note")), found


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
