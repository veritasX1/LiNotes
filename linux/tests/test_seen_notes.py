"""Was von geteilten Notizen auf diesem Computer gemerkt wird, ist nicht lesbar und gehört zu einem Account.
Erfundene Notizen, kein Fenster: python3 tests/test_seen_notes.py"""

import os

import test_rejected  # noqa: F401 (own folders for this test)
from linotes import activity, sync, uiprefs

KEY, OTHER = os.urandom(32), os.urandom(32)


def note(text, when=5, **data):
    body = [{"t": "title", "x": "Ausflug"}, {"t": "body", "x": text}]
    return {"id": "n1", "kind": "note", "share": "s1", "owner": 1, "updated_by": 2, "data": {"modified": when, "body": body, **data}}, body


def main():
    assert str(uiprefs.PREFS).startswith(str(sync.DATA_DIR)) and "/.local/share/linotes" not in str(uiprefs.PREFS)
    activity.since()
    first, blocks = note("Treffpunkt Brunnen")
    activity.remember(first, blocks, KEY)
    kept = uiprefs.PREFS.read_text()
    assert "Brunnen" not in kept and "Ausflug" not in kept
    assert uiprefs.PREFS.stat().st_mode & 0o777 == 0o600
    later, changed = note("Treffpunkt Bahnhof", 50)
    assert activity.unread(later, 1) and activity.changes(later, changed, 1, KEY) == [1], "geänderte Zeile"
    assert activity.fingerprints("n1", ["a"], KEY) != activity.fingerprints("n2", ["a"], KEY) != activity.fingerprints("n2", ["a"], OTHER)

    # locked: when, not what
    locked, blocks = note("Geheimer Ort", 60, enc="x")
    activity.remember(locked, blocks, KEY)
    assert uiprefs.get(activity.KEY) == {"n1": {"t": 60}} and activity.changes(dict(locked, data=dict(locked["data"], modified=99)), blocks, 1, KEY) is None

    # from 2.3: the text goes, the comparison still works; locked and deleted ones lose theirs altogether
    old = {"t": 5, "l": ["title:Ausflug", "body:Treffpunkt Brunnen"]}
    uiprefs.put(activity.KEY, {"n1": dict(old), "n2": dict(old)})
    activity.forget_text(KEY, lambda note_id: note_id == "n2")
    assert "Brunnen" not in uiprefs.PREFS.read_text() and uiprefs.get(activity.KEY)["n2"] == {"t": 5}
    assert activity.changes(later, changed, 1, KEY) == [1]

    # another account signs in: nothing of the one before, the settings of the app stay
    uiprefs.put("mentions_seen", {"n1": 1})
    uiprefs.put("text_size", 3)
    test_rejected.person("erika")
    assert uiprefs.get(activity.KEY) is None and uiprefs.get("mentions_seen") is None and uiprefs.get("text_size") == 3
    print("ok – Gesehene Notizen")


if __name__ == "__main__":
    main()
