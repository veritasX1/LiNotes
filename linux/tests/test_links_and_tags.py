"""„Verlinkt von“ (Karte a4cbb82d) und Tags mit Ebenen (3644f8a0), dieselben Fälle wie LinksAndTagsTest unter Android.
Kein Fenster: python3 tests/test_links_and_tags.py"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from linotes import model, sync  # noqa: E402


def note(name, text="", link=None, when=1, **more):
    block = {"t": "body", "x": text}
    if link:
        block["s"] = [[0, len(text), "n:" + link]]
    return {"id": name, "kind": "note", "data": {"body": [{"t": "title", "x": name}, block], "modified": when, **more}}


def test_linked_from():
    notes = [note("ziel", "sich selbst", "ziel"), note("alt", "Ziel", "ziel", 5), note("neu", "Ziel", "ziel", 9), note("ohne", "ziel"),
             note("anderswo", "x", "alt"), note("weg", "Ziel", "ziel", trashed=3), note("geheim", "Ziel", "ziel", enc={"v": 1})]
    assert [n["id"] for n in model.linked_from(notes, "ziel")] == ["neu", "alt"]
    assert model.linked_from(notes, "neu") == []


def test_levels():
    tags = lambda text: model.note_tags(note("n", text))  # noqa: E731
    assert tags("#Projekt/LiNotes und #haus") == {"projekt/linotes", "haus"}
    assert tags("#projekt/prevux/doku, dann Schluss.") == {"projekt/prevux/doku"}
    assert tags("#a/ und #b/c. https://example.org/#anker") == {"a", "b/c"}, "ein Schrägstrich allein ist keine Ebene"
    assert model.tag_levels({"projekt/linotes", "a/b/c", "projekte"}) == {"projekt", "projekt/linotes", "a", "a/b", "a/b/c", "projekte"}
    assert model.tag_within("projekt", "projekt") and model.tag_within("projekt/linotes", "projekt")
    assert not model.tag_within("projekte", "projekt") and not model.tag_within("projekt", "projekt/linotes")


def test_note_of_the_day():
    day = datetime.date(2026, 12, 31)
    mine = lambda name, **more: {**note(name, **more), "owner": 7}          # noqa: E731
    notes = [mine("gestern", day="2026-12-30"), mine("spaeter", day="2026-12-31", created=9), mine("heute", day="2026-12-31", created=5),
             mine("weg", day="2026-12-31", created=1, trashed=3), {**note("von Ben", day="2026-12-31", created=2), "owner": 8}, mine("ohne")]
    assert model.day_note(notes, day, 7)["id"] == "heute"
    assert model.day_note(notes, datetime.date(2027, 1, 1), 7) is None
    assert model.day_id(day, 7) == "day-7-2026-12-31"
    assert sync.remap_id("day--1-2026-12-31", 7) == "day-7-2026-12-31"


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
