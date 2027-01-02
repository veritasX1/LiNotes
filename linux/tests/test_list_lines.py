"""Listenzeilen verbinden und lösen (LS-2026-316, wie auf Android)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")

from linotes.editor import NoteEditor  # noqa: E402


def lines(editor):
    return [(block["t"], block.get("x")) for block in editor.to_blocks()][1:]


def ends():
    """b078c9e1: Enter that ends a list, a code block or a note box leaves the line below alone; also below a divider and a collapsed heading."""
    for below in ("body", "heading", "subheading", "check"):
        def enter(*above, line, below=below):
            editor = NoteEditor()
            editor.load_blocks([{"t": "title", "x": "T"}, *above, {"t": below, "x": "Danach"}, {"t": "body", "x": "Ende"}])
            editor.buffer.place_cursor(editor.line_bounds(line)[1])
            assert editor.handle_return()
            return lines(editor)
        rest = [("body", ""), (below, "Danach"), ("body", "Ende")]
        for kind in ("bullet", "dash", "number", "check", "code", "info"):
            assert (found := enter({"t": kind, "x": "Eins"}, {"t": kind, "x": ""}, line=2)) == [(kind, "Eins"), *rest], found
        assert (found := enter({"t": "heading", "x": "Eins", "z": True}, line=1)) == [("heading", "Eins"), *rest], found
        assert (found := enter({"t": "body", "x": "---"}, line=1)) == [("divider", None), *rest], found


def main():
    for kind in ("bullet", "dash", "number", "check", "quote", "info"):
        def load(kind=kind):
            editor = NoteEditor()
            editor.load_blocks([{"t": "title", "x": "T"}, {"t": kind, "x": "Eins"}, {"t": kind, "x": "Zwei"}, {"t": "body", "x": "Ende"}])
            return editor
        # the line break selected and deleted: one line of the same kind
        editor = load()
        editor.buffer.select_range(editor.line_bounds(1)[1], editor.line_bounds(2)[0])
        editor.buffer.delete_selection(True, True)
        assert lines(editor) == [(kind, "EinsZwei"), ("body", "Ende")], lines(editor)
        # Backspace before the second line takes only its own mark, a second one joins the lines
        editor = load()
        editor.buffer.place_cursor(editor.line_bounds(2)[0])
        assert editor.handle_backspace()
        assert lines(editor) == [(kind, "Eins"), ("body", "Zwei"), ("body", "Ende")], lines(editor)
        if not editor.handle_backspace():
            editor.buffer.backspace(editor.buffer.get_iter_at_mark(editor.buffer.get_insert()), True, True)
        assert lines(editor) == [(kind, "EinsZwei"), ("body", "Ende")], lines(editor)
    ends()
    print("ok – Listenzeilen")


if __name__ == "__main__":
    main()
