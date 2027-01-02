"""Lesezeichen (Karte 8e7f3e21): die gemeinsamen Prüffälle mit Android, Ablage in den Einstellungen, zwei Geräte."""

import json
from pathlib import Path

import test_rejected as t
from linotes import marks, merge

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared/lesezeichen/faelle.json").read_text())


def main():
    data = CASES["notizen"].get
    for case in CASES["faelle"]:
        before, mark = case["vorher"], case["was"]
        done = {"toggle": lambda: marks.toggle(before, mark), "sperren": lambda: marks.locked(before, mark["n"]),
                "geloescht": lambda: marks.deleted(before, mark["n"]),
                "auf": lambda: marks.move(before, mark, -1, lambda m: marks.usable(m, data)),
                "ab": lambda: marks.move(before, mark, 1, lambda m: marks.usable(m, data))}[case["tun"]]()
        assert done == case["nachher"], (case["name"], done)
    seen = CASES["sichtbar"]
    assert [n for n, mark in enumerate(seen["marks"]) if marks.usable(mark, data)] == seen["davon"]
    assert marks.of({"marks": "kaputt"}) == [] == marks.of({}) and marks.of({"marks": [1, {"k": "note", "n": "a"}]}) == [{"k": "note", "n": "a"}]

    engine = t.person("erika")
    engine.sync_now()
    engine.set_pro_features(True)
    engine.set_marks([marks.note("a"), marks.search(" Zug ", "all")])
    assert engine.marks() == [{"k": "note", "n": "a"}, {"k": "search", "q": "Zug", "in": "all"}]
    engine.update_settings(note_sort="title")
    assert len(engine.marks()) == 2, "andere Einstellungen lassen sie stehen"
    engine.set_marks([])
    assert "marks" not in engine.settings() and engine.pro_features()

    # deleted for good: the text of its heading goes as well
    note = engine.put("note", {"folder": "f", "body": [{"t": "title", "x": "Plan"}]}, notify=False)["id"]
    engine.set_marks([marks.search("Zug", "all"), marks.note(note), marks.heading(note, "Geheimer Teil")])
    engine.delete(note, notify=False)
    assert engine.marks() == [marks.search("Zug", "all")]

    # two devices at the same time: both stay, what one took away is gone
    start = {"marks": [marks.note("a"), marks.note("b")]}
    data, _copy = merge.merge("settings", start, {"marks": [marks.note("a"), marks.note("b"), marks.note("mine")]},
                              {"marks": [marks.note("b"), marks.note("theirs")]}, "Konflikt")
    assert sorted(mark["n"] for mark in data["marks"]) == ["b", "mine", "theirs"], data
    print("ok – Lesezeichen")


if __name__ == "__main__":
    main()
