"""Objekte mit falschen Werten bleiben anzeigbar, gute und unbekannte unverändert (Karte 4d037c81). Ohne Fenster und Server, erfundene Notizen:
python3 tests/test_shape.py"""

import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_broken_objects as broken  # noqa: E402  (first: it sets the folders)
from linotes import e2e, model, plans, shape  # noqa: E402

NOW = 1767200000.5
WRONG = [None, True, 0, 7, -1, 1.5, float("nan"), float("inf"), 1e300, 10 ** 400, "", "x", "a\0b", "\ud800", [], [1], ["x"], [None], [[1]], [{}], [{"x": 7}], {}, {"x": 1},
         {"a": [1]}]
GOOD = {
    "note": {"folder": "notes-1", "title": "Titel", "preview": "Pässe", "created": NOW, "modified": NOW, "pinned": True, "trashed": NOW, "archived": NOW, "day": "2026-12-31",
             "template": True, "aliases": ["Einkauf"], "conflict": True, "enc": {"n": "AAAA", "c": "BBBB"}, "body": [
                 {"t": "title", "x": "Reise"}, {"t": "check", "x": "Pässe", "c": True, "l": 1, "s": [[0, 5, "b"], [0, 5, "n:abc"], [0, 5, "nh:Teil"]]},
                 {"t": "heading", "x": "", "z": True, "a": "center"}, {"t": "code", "x": "a = 1", "lang": "python"}, {"t": "divider"},
                 {"t": "image", "f": "0a:1b", "w": 320, "x": ""}, {"t": "file", "f": "local:ab", "n": "A.ogg", "m": "audio/ogg", "b": 2140, "d": 12.4},
                 {"t": "link", "u": "https://example.org", "n": "Seite", "ds": "Text", "dm": "example.org", "f": None},
                 {"t": "table", "r": [["A", ""], ["C", "D"]], "x": "A | \nC | D"}]},
    "folder": {"name": "Ordner", "order": 1.5, "parent": None}, "list": {"name": "Einkauf", "color": "gelb", "grocery": True, "order": 0, "folder": None},
    "item": {"list": "l", "text": "Brot", "done": True, "order": NOW, "by": 3, "done_by": None, "category": None},
    "board": {"name": "Aufgaben", "order": 0, "dev": True, "sort": "due", "colors": {"Erika": "mint"}}, "column": {"board": "b", "name": "Offen", "order": 2},
    "card": {"board": "b", "column": "c", "title": "Karte", "notes": "[Erika 01.01. 10:00] Text", "order": 1, "due": None, "priority": "hoch", "assignee": 3,
             "created_by": 3, "created": NOW, "done_at": None, "impact": "", "verification": "", "version": "2.6", "commits": [{"h": "abc", "m": "Text"}],
             "files": [{"f": "0a:1b", "n": "a.png", "m": "image/png", "b": 10}], "evidence": [{"f": "0a:1b", "n": "a", "h": "ff", "at": NOW, "by": 3}],
             "history": [{"c": "c", "n": "Offen", "at": NOW, "by": 3}]},
    "plan": {"name": "Plan", "mode": "grid", "cols": {"type": "weeks", "count": 4, "labels": ["a", ""], "start": "2026-12-28"}, "rows": ["Bad", ""],
             "cells": [[None, {"x": "Erika", "k": "mint"}], []], "rot": {"people": ["Erika", ""], "start": "2026-12-28"},
             "tasks": [{"x": "Bau", "from": "2026-12-01", "to": "2026-12-05", "k": "blue", "m": False, "moved": [{"was": "2026-11-01", "at": NOW, "by": 3}]}]},
    "share": {"name": "Ordner", "target": "x", "keys": {"3": {"e": "a"}}, "moved_to": None},
}


def test_good_ones_pass_as_they_are():
    for kind, data in GOOD.items():
        before = copy.deepcopy(data)
        assert shape.shown(kind, data) is data and data == before, kind
    for kind, data in (("settings", {"name": 7}), ("vault", {"x": [1]}), ("Neues", {"name": [1]}), (7, {"name": 1}), (["x"], {"name": 1})):
        assert shape.shown(kind, data) is data, kind


def places(value, at=()):
    """Every place in a value: (path)."""
    yield at
    for key, entry in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from places(entry, at + (key,))


def put_at(value, path, new):
    value = copy.deepcopy(value)
    here = value
    for key in path[:-1]:
        here = here[key]
    here[path[-1]] = new
    return value


def use(kind, data, engine):
    """What the views do with it."""
    obj = {"id": "kaputt", "kind": kind, "data": data, "owner": 99, "updated": NOW, "share": None}
    json.dumps(data).encode()
    if kind == "note":
        notes = [obj, {"id": "gut", "kind": "note", "data": {"body": [{"t": "title", "x": "Gut"}], "modified": NOW}, "owner": 1, "updated": NOW}]
        for order in ("modified", "created", "title"):
            for _note, _group, stamp in model.sort_notes(notes, order):
                model.short_date(stamp), model.long_date(stamp)
        model.note_title(obj), model.note_preview(obj), model.note_image(obj), model.note_tags(obj), model.footnotes(model.note_blocks(obj))
        model.note_matches(obj, "gut"), model.link_choices(notes, query="g"), model.heading_choices(notes, "gut"), model.linked_from(notes, "abc")
        model.mentions_of(model.note_blocks(obj), 1), model.is_empty_body(model.note_blocks(obj)), model.block_lines(model.note_blocks(obj))
        [model.refresh_note_links(block, lambda _id: "Neu", lambda _uid: "Erika") for block in model.note_blocks(obj)]
        [(model.table_rows(block), int(block.get("l", 0)), int(block.get("b") or 0), float(block.get("d") or 0)) for block in model.note_blocks(obj)]
    elif kind in ("folder", "list", "board", "column", "item"):
        model.folder_sort_key(obj), model.folder_path(engine, obj), engine.get(data.get("folder")), sorted([data.get("order", 0), 1])
        (data.get("text", "") + data.get("name", "")).lower(), {data.get("board"), data.get("list"), data.get("category")}
        [name + color for name, color in (data.get("colors") or {}).items()]
    elif kind == "card":
        model.card_dates(obj, True), model.card_search_text(obj, engine.user_name), model.comment_heads(data.get("notes")), model.clip_text(data.get("notes"), 50)
        [model.sort_cards([obj, obj], sort) for sort in ("", "due", "priority")]
        [(model.moment_label(step["at"]) if step.get("at") else "", engine.user_name(step.get("by"))) for step in data.get("history") or []]
    elif kind == "plan":
        labels, grid = plans.column_labels(data), plans.cells(data)
        plans.today_column(data), [plans.cell_text(data, r, c) for r in range(len(grid)) for c in range(len(labels))], [plans.day(t.get("from")) for t in data.get("tasks") or []]


def test_every_place_with_every_wrong_value():
    engine, tried = broken.engine(), 0
    for kind, good in GOOD.items():
        base = {key: value for key, value in good.items() if key not in ("enc", "trashed")}
        for path in places(base):
            for wrong in WRONG if path else ():
                data = put_at(base, path, wrong)
                stored = copy.deepcopy(data)
                told = shape.shown(kind, data)
                assert repr(data) == repr(stored), (kind, path, "changed what was given")
                assert shape.shown(kind, told) is told, (kind, path, wrong)
                try:
                    use(kind, told, engine)
                except Exception as error:
                    raise AssertionError(f"{kind} {path} {wrong!r}: {error!r}") from error
                tried += 1
    assert tried > 2000, tried


def test_only_what_is_wrong_goes():
    note = {"body": [{"t": "title", "x": 7}, "x", None, {"t": "body", "x": "Gut", "s": [[0, 3, "b"], [0, "x", "i"], [0.0, 3, "u"]], "neu": {"a": [1]}}, {"t": "Neues", "q": [7]}],
            "modified": "x", "folder": [1], "pinned": "ja", "neu": [1, {"x": 2}]}
    assert shape.shown("note", note) == {"body": [{"t": "title", "x": "7"}, {"t": "body", "x": "Gut", "s": [[0, 3, "b"], [0, 3, "u"]], "neu": {"a": [1]}}, {"t": "Neues", "q": [7]}],
                                         "pinned": True, "neu": [1, {"x": 2}]}
    plan = {"rows": ["a", 7, None], "cells": [7, [{"x": "a"}, 7]], "cols": {"type": "weekdays", "count": 1e300}}
    assert shape.shown("plan", plan) == {"rows": ["a", "7", ""], "cells": [[], [{"x": "a"}, None]], "cols": {"type": "weekdays"}}


def test_a_restart_and_an_edit():
    """The stored object stays; what a newer LiNotes wrote is still there after an edit."""
    e = broken.engine()
    key = e.key_for(None)
    data = {"title": "Neu", "modified": "x", "neues Feld": {"a": [1, 2]}}
    body = {"body": [{"t": "title", "x": "Neu"}, {"t": "Neues", "x": "Zeile", "q": [7]}, 5]}
    sealed = {"v": 2, "m": e2e.seal(key, data, "kaputt|m"), "b": e2e.seal(key, body, "kaputt|b")}
    broken.put_broken(e, copy.deepcopy(sealed))
    e.restore()
    assert {"n1", "n2", "kaputt"} <= {o["id"] for o in e.objects("note")} and e.state["remote"]["kaputt"]["data"] == sealed
    assert e.get("kaputt")["data"] == {"title": "Neu", "neues Feld": {"a": [1, 2]}, "body": body["body"][:2]}
    e.update("kaputt", modified=NOW)
    e.rebuild()
    after = {name: value for name, value in e.get("kaputt")["data"].items() if name != "preview"}          # made anew with each edit
    assert after == {"title": "Neu", "modified": NOW, "neues Feld": {"a": [1, 2]}, "body": body["body"][:2]}


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
