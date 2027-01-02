"""Collapsible sections (like Apple): headings fold their content up to the next heading
of the same or a higher rank; the state is saved as "z" on the heading block."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")

from linotes.editor import NoteEditor  # noqa: E402

NOTE = [
    {"t": "title", "x": "Plan"},
    {"t": "heading", "x": "Woche 1"},
    {"t": "body", "x": "Montag"},
    {"t": "subheading", "x": "Details"},
    {"t": "check", "x": "Einkaufen"},
    {"t": "heading", "x": "Woche 2"},
    {"t": "body", "x": "Dienstag"},
]


def hidden(editor):
    """Text lines that are hidden right now."""
    buffer = editor.buffer
    tag = buffer.get_tag_table().lookup("folded")
    result = []
    for line in range(buffer.get_line_count()):
        start, end, _w = editor.line_bounds(line)
        if start.has_tag(tag):
            result.append(buffer.get_text(start, end, True))
    return result


def empty_headings():
    """5778ce09: a heading without text is never collapsed, or nobody finds what is below it. The same on Android."""
    def cleared(line, keep=""):
        editor = NoteEditor()
        editor.load_blocks(NOTE)
        editor.toggle_fold(line)
        assert hidden(editor)
        start, end, _w = editor.line_bounds(line)
        editor.buffer.begin_user_action()
        editor.buffer.delete(start, end)
        editor.buffer.insert(editor.line_bounds(line)[0], keep)
        editor.buffer.end_user_action()
        return editor
    for line, keep in ((1, ""), (1, "  "), (3, "")):
        editor = cleared(line, keep)
        assert hidden(editor) == [], (line, keep, hidden(editor))
        assert "z" not in editor.to_blocks()[line] and not editor.has_section_body(line), "kein Dreieck"
        # typed anew: it stays open
        editor.buffer.insert(editor.line_bounds(line)[0], "Neu")
        assert hidden(editor) == [] and "z" not in editor.to_blocks()[line]
        editor.toggle_fold(line)
        assert hidden(editor), "mit Text wieder einklappbar"
    # Letter by letter, from the end
    editor = NoteEditor()
    editor.load_blocks(NOTE)
    editor.toggle_fold(1)
    for left in range(len("Woche 1"), 0, -1):
        assert hidden(editor), left
        editor.buffer.place_cursor(editor.line_bounds(1)[1])
        editor.buffer.backspace(editor.buffer.get_iter_at_mark(editor.buffer.get_insert()), True, True)
    assert hidden(editor) == []
    # Notes that already have it show their text again, also inside another section that is opened later
    editor.load_blocks([dict(block, x="", z=True) if number == 1 else block for number, block in enumerate(NOTE)])
    assert hidden(editor) == [] and "z" not in editor.to_blocks()[1]
    editor.load_blocks([dict(block, z=True) if number == 1 else dict(block, x=" ", z=True) if number == 3 else block for number, block in enumerate(NOTE)])
    editor.toggle_fold(1)
    assert hidden(editor) == [] and "z" not in editor.to_blocks()[3]
    editor.toggle_fold(3)
    assert hidden(editor) == [], "eine leere klappt nicht zu"


def never_vanishes():
    """c8d4b53b: what is to be seen while one works on it stays so – the collapsed section it gets into opens."""
    def b(kind, text, folded=False):
        return {"t": kind, "x": text, **({"z": True} if folded else {})}

    def load(*blocks):
        editor = NoteEditor()
        editor.load_blocks([b("title", "T"), *blocks])
        return editor

    def folded(editor):
        return [block["x"] for block in editor.to_blocks() if block.get("z")]
    third = (b("heading", "Drei", True), b("body", "c"))          # has nothing to do with it: stays collapsed

    # typing in the empty line below
    for rest in ((), third):
        editor = load(b("heading", "Eins", True), b("body", "a"), b("body", ""), *rest)
        if not rest:
            editor.buffer.insert(editor.buffer.get_end_iter(), "\n")          # an empty last line is not loaded
        assert hidden(editor) == ["a"] + ["c"] * bool(rest), hidden(editor)
        editor.buffer.place_cursor(editor.line_bounds(3)[0])
        editor.buffer.insert_interactive_at_cursor(" ", -1, True)
        assert folded(editor)[0] == "Eins", "ein Leerzeichen klappt nichts auf"
        for letter in "neu":
            editor.buffer.insert_interactive_at_cursor(letter, -1, True)
            assert hidden(editor) == ["c"] * bool(rest), hidden(editor)
        assert folded(editor) == ["Drei"] * bool(rest)

    def two(**more):
        return load(b("heading", "Eins", True), b("body", "a"), b("heading", "Zwei", **more), b("body", "b"), *third)
    # the next heading becomes something else, or is gone
    for style in ("body", "subheading", "bullet"):
        editor = two()
        editor.buffer.place_cursor(editor.line_bounds(3)[1])
        editor.set_line_style(3, style)
        editor.on_changed(editor.buffer)
        assert (hidden(editor), folded(editor)) == (["c"], ["Drei"]), (style, hidden(editor))
    editor = two()
    editor.buffer.delete(editor.line_bounds(3)[0], editor.line_bounds(4)[0])
    assert (hidden(editor), folded(editor)) == (["c"], ["Drei"]), hidden(editor)
    editor = two()          # only its text: the empty heading still ends the section above
    editor.buffer.delete(*editor.line_bounds(3)[:2])
    assert (hidden(editor), folded(editor)) == (["a", "c"], ["Eins", "Drei"]), hidden(editor)
    editor = two(folded=True)
    editor.buffer.place_cursor(editor.line_bounds(3)[0])
    editor.buffer.backspace(editor.buffer.get_iter_at_mark(editor.buffer.get_insert()), True, True)
    assert (hidden(editor), folded(editor)) == (["c"], ["Drei"]), hidden(editor)

    # what has nothing to do with it opens nothing, the triangle still folds, undo takes nothing out of sight
    editor = two()
    editor.buffer.insert(editor.line_bounds(4)[1], " und mehr")
    assert folded(editor) == ["Eins", "Drei"] and hidden(editor) == ["a", "c"]
    editor.toggle_fold(3)
    assert folded(editor) == ["Eins", "Zwei", "Drei"]
    editor = two()
    editor.buffer.begin_user_action()
    editor.buffer.delete(editor.line_bounds(3)[0], editor.line_bounds(4)[0])
    editor.buffer.end_user_action()
    editor.buffer.undo()
    assert "b" not in hidden(editor) and "Zwei" not in hidden(editor), hidden(editor)


def main():
    editor = NoteEditor()
    editor.load_blocks(NOTE)
    assert editor.section_end(1) == 4 and editor.section_end(3) == 4 and editor.section_end(5) == 6
    # Collapse "Woche 1": everything up to "Woche 2" disappears, nothing is lost when saving.
    editor.toggle_fold(1)
    assert hidden(editor) == ["Montag", "Details", "Einkaufen"]
    blocks = editor.to_blocks()
    assert blocks[1] == {"t": "heading", "x": "Woche 1", "z": True}
    assert [b["x"] for b in blocks] == [b["x"] for b in NOTE]
    # Loading keeps it collapsed (also on the other device).
    other = NoteEditor()
    other.load_blocks(blocks)
    assert hidden(other) == ["Montag", "Details", "Einkaufen"]
    # A subheading only folds its own part.
    other.toggle_fold(1)
    other.toggle_fold(3)
    assert hidden(other) == ["Einkaufen"]
    assert "z" not in other.to_blocks()[1] and other.to_blocks()[3]["z"] is True
    # Enter on a collapsed heading opens it, like typing into it in Notes.
    editor.buffer.place_cursor(editor.line_bounds(1)[1])
    editor.handle_return()
    assert hidden(editor) == [] and "z" not in editor.to_blocks()[1]
    empty_headings()
    never_vanishes()
    print("ok – Einklappbare Abschnitte")


if __name__ == "__main__":
    main()
