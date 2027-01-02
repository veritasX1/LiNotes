"""Alternative Titel (Karte 40fa387d), dieselben Fälle wie AliasTest unter Android. Kein Fenster: python3 tests/test_aliases.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from linotes import model  # noqa: E402


def note(name, **more):
    return {"id": name, "kind": "note", "data": {"body": [{"t": "title", "x": name}], "modified": 1, **more}}


def test_what_is_typed():
    typed = lambda text: model.with_aliases({"x": 1}, text)          # noqa: E731
    assert typed(" Einkauf ,, Vorräte, einkauf ,\nWochen  liste") == {"x": 1, "aliases": ["Einkauf", "Vorräte", "Wochen liste"]}
    assert typed(" , ") == {"x": 1}
    assert len(typed(",".join(map(str, range(30))))["aliases"]) == 10 and len(typed("x" * 500)["aliases"][0]) == 80
    assert model.with_aliases({"aliases": ["alt"]}, "") == {}


def test_found_by_them():
    notes = [note("Wochenliste", aliases=["Einkauf", "Vorräte"]), note("Garten"), note("Tresor", aliases=["Geheimes"], title="Tresor", enc={"v": 1})]
    found = lambda query: [n["id"] for n in notes if model.note_matches(n, query)]          # noqa: E731
    assert found("vorr") == ["Wochenliste"] == found("wochen") and found("nichts davon") == [] and found("geheim") == ["Tresor"]
    assert [model.note_title(n) for n in model.link_choices(notes, None, "EINK")] == ["Wochenliste"]


def test_something_else_in_the_field():
    for wrong in ("Text", 5, {}, None, [1, None, "  ", {}]):
        assert model.aliases(note("T", aliases=wrong)) == [], wrong


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
