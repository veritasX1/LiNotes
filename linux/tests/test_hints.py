"""Hinweis-Kästen (Karte b51e91a0): die gemeinsamen Prüffälle mit Android, Eingabe, Umwandeln, Einklappen."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")

from linotes import hints  # noqa: E402
from linotes.editor import NoteEditor  # noqa: E402

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared/hinweise/faelle.json").read_text())


def b(kind, text="", folded=False):
    return {"t": kind, "x": text, **({"z": True} if folded else {})}


def load(*blocks):
    editor = NoteEditor()
    editor.load_blocks(list(blocks))
    return editor


def visible(editor):
    buffer = editor.buffer
    tag = buffer.get_tag_table().lookup("folded")
    return [buffer.get_text(*editor.line_bounds(line)[:2], True) for line in range(buffer.get_line_count())
            if not editor.line_bounds(line)[0].has_tag(tag)]


def at(editor, line, end=True):
    editor.buffer.place_cursor(editor.line_bounds(line)[1 if end else 0])


def kinds(editor):
    return [(block["t"], block.get("x")) for block in editor.to_blocks()]


def main():
    assert list(hints.KINDS) == CASES["arten"] == list(hints.LABELS) == list(hints.COLORS)
    for case, boxes in CASES["kaesten"]:
        assert [[i, hints.end(case, i)] for i in range(len(case)) if hints.begins(case, i)] == boxes, case
        editor = load(*(b(kind, f"Zeile {n}") if kind != "image" else {"t": "divider"} for n, kind in enumerate(case)))
        assert [list(box) for box in editor.boxes()] == boxes, (case, editor.boxes())
        assert [block["t"] for block in editor.to_blocks()] == [kind if kind != "image" else "divider" for kind in case]
    for case in CASES["eingeklappt"]:
        blocks = [b(*block) for block in case["vorher"]]
        editor = load(*blocks)
        assert visible(editor) == case["sichtbar"], (case, visible(editor))
        assert [(block["t"], block["x"]) for block in blocks] == kinds(editor), "nichts geht verloren"

    # 5778ce09: whoever deletes the first line of a collapsed box still sees the rest, also after typing anew
    editor = load(b("title", "A"), b("info", "Eins", True), b("info", "Zwei"), b("body", "Danach"))
    assert visible(editor) == ["A", "Eins", "Danach"]
    editor.buffer.delete(*editor.line_bounds(1)[:2])
    assert visible(editor) == ["A", "", "Zwei", "Danach"] and "z" not in editor.to_blocks()[1] and not editor.foldable_box(1)
    editor.buffer.insert(editor.line_bounds(1)[0], "Neu")
    assert visible(editor) == ["A", "Neu", "Zwei", "Danach"] and "z" not in editor.to_blocks()[1] and editor.foldable_box(1)

    # c8d4b53b: a line that is to be seen and becomes part of a collapsed box opens it
    editor = load(b("title", "A"), b("info", "Eins", True), b("info", "Zwei"), b("body", "Danach"))
    at(editor, 3)
    editor.set_line_style(3, "info")
    editor.on_changed(editor.buffer)
    assert visible(editor) == ["A", "Eins", "Zwei", "Danach"] and "z" not in editor.to_blocks()[1]

    # Enter goes on with the box, on an empty line it ends
    editor = load(b("title", "A"), b("info", "Eins"), b("body", "Danach"))
    at(editor, 1)
    editor.handle_return()
    assert kinds(editor)[1:3] == [("info", "Eins"), ("info", "")] and editor.boxes() == [(1, 2)]
    editor.handle_return()
    assert kinds(editor) == [("title", "A"), ("info", "Eins"), ("body", ""), ("body", "Danach")]
    # the same at the very end of a note, where an empty line has nothing to carry its kind
    editor = load(b("title", "A"), b("ask", "Eins"))
    at(editor, 1)
    editor.handle_return()
    assert editor.boxes() == [(1, 2)] and kinds(editor)[2] == ("ask", "")
    editor.buffer.insert_at_cursor("Zwei")
    assert kinds(editor)[1:] == [("ask", "Eins"), ("ask", "Zwei")]
    # Backspace at the beginning makes it normal text
    at(editor, 1, end=False)
    assert editor.handle_backspace() and kinds(editor)[1:] == [("body", "Eins"), ("ask", "Zwei")]

    # choosing: once more takes the box away, another kind changes it
    editor = load(b("title", "A"), b("body", "Eins"), b("body", "Zwei"))
    editor.buffer.select_range(editor.line_bounds(1)[0], editor.line_bounds(2)[1])
    editor.apply_paragraph("tip")
    assert editor.boxes() == [(1, 2)]
    editor.apply_paragraph("warn")
    assert kinds(editor)[1:] == [("warn", "Eins"), ("warn", "Zwei")]
    editor.apply_paragraph("warn")
    assert kinds(editor)[1:] == [("body", "Eins"), ("body", "Zwei")] and not editor.boxes()

    # collapsed it is one thing
    blocks = [b("title", "A"), b("tip", "Eins", True), b("tip", "Zwei"), b("tip", "Drei"), b("body", "Danach")]
    editor = load(*blocks)
    assert editor.to_blocks() == blocks and visible(editor) == ["A", "Eins", "Danach"]
    at(editor, 1)
    editor.apply_paragraph("ask")
    assert editor.to_blocks() == [blocks[0], b("ask", "Eins", True), b("ask", "Zwei"), b("ask", "Drei"), blocks[4]] and visible(editor) == ["A", "Eins", "Danach"]
    editor.apply_paragraph("ask")
    assert editor.to_blocks() == [blocks[0], b("body", "Eins"), b("body", "Zwei"), b("body", "Drei"), blocks[4]] and len(visible(editor)) == 5
    editor.apply_paragraph("heading")
    assert "z" not in editor.to_blocks()[1], "ein alter Vermerk klappt nichts ein"
    # into something else only the first line changes, the rest stays a box and is to be seen
    editor = load(*blocks)
    at(editor, 1)
    editor.apply_paragraph("heading")
    assert kinds(editor)[1:4] == [("heading", "Eins"), ("tip", "Zwei"), ("tip", "Drei")] and len(visible(editor)) == 5
    # Enter opens it; folding by hand and back
    editor = load(*blocks)
    at(editor, 1)
    editor.handle_return()
    assert len(visible(editor)) == 6 and not any("z" in block for block in editor.to_blocks())
    editor.toggle_fold(1)
    assert visible(editor) == ["A", "Eins", "Danach"]
    editor.toggle_fold(1)
    assert len(visible(editor)) == 6
    # room above and below only at the edges
    table = editor.buffer.get_tag_table()
    edges = lambda name: [line for line in range(editor.buffer.get_line_count()) if editor.line_bounds(line)[0].has_tag(table.lookup(name))]          # noqa: E731
    assert (edges("box-first"), edges("box-last")) == ([1], [4]), (edges("box-first"), edges("box-last"))
    editor.toggle_fold(1)
    assert (edges("box-first"), edges("box-last")) == ([1], [1])

    # readable: 4.5:1 for the text, 3:1 for the sign, light and dark
    def light(rgb):
        return sum(share * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for share, c in zip((0.2126, 0.7152, 0.0722), rgb))

    def contrast(one, two):
        high, low = sorted((light(one), light(two)), reverse=True)
        return (high + 0.05) / (low + 0.05)
    for kind in hints.KINDS:
        for dark, paper, ink in ((False, (1, 1, 1), (0, 0, 0)), (True, (0.12, 0.12, 0.13), (1, 1, 1))):
            *tint, share = hints.ground(kind, dark)
            ground = [share * c + (1 - share) * p for c, p in zip(tint, paper)]
            assert contrast(ink, ground) >= 4.5 and contrast(hints.color(kind, dark), ground) >= 3, (kind, dark)
    print("ok – Hinweis-Kästen")


if __name__ == "__main__":
    main()
