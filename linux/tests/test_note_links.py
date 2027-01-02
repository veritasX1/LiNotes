"""Links between notes (">>", like Apple's Notes): saved as span "n:<id>",
showing the current title of the linked note."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")

from linotes import model, report  # noqa: E402
from linotes.editor import NoteEditor  # noqa: E402


def test_model():
    titles = {"a": "Einkauf Samstag", "b": None}
    block = {"t": "body", "x": "siehe Einkauf und mehr", "s": [[6, 13, "n:a"], [18, 22, "b"], [0, 5, "i"]]}
    updated = model.refresh_note_links(block, titles.get)
    # The link shows the new title, later spans move along, earlier ones stay.
    assert updated["x"] == "siehe Einkauf Samstag und mehr"
    assert [6, 21, "n:a"] in updated["s"] and [26, 30, "b"] in updated["s"] and [0, 5, "i"] in updated["s"]
    # Gone notes keep the old text; unchanged blocks come back as they are.
    gone = {"t": "body", "x": "alt", "s": [[0, 3, "n:b"]]}
    assert model.refresh_note_links(gone, titles.get) is gone
    notes = [{"id": "a", "data": {"body": [{"t": "title", "x": "Apfel"}], "modified": 1}},
             {"id": "b", "data": {"body": [{"t": "title", "x": "Birne"}], "modified": 2}},
             {"id": "c", "data": {"body": [{"t": "title", "x": "Apfelkuchen"}], "modified": 3, "trashed": True}}]
    assert [n["id"] for n in model.link_choices(notes)] == ["b", "a"]
    assert [n["id"] for n in model.link_choices(notes, exclude="b", query="apf")] == ["a"]
    # PDF: the link is drawn like a link.
    assert "underline='single'" in report.block_markup({"x": "Apfel", "s": [[0, 5, "n:a"]]})


def test_editor():
    titles = {"a": "Einkauf Samstag"}
    editor = NoteEditor()
    editor.note_title = titles.get
    editor.load_blocks([{"t": "title", "x": "Plan"}, {"t": "body", "x": "siehe Einkauf", "s": [[6, 13, "n:a"]]}])
    assert editor.to_blocks()[1] == {"t": "body", "x": "siehe Einkauf Samstag", "s": [[6, 21, "n:a"]]}

    # Typing right after the link does not make the link longer.
    buffer = editor.buffer
    buffer.place_cursor(buffer.get_end_iter())
    buffer.insert_at_cursor("!")
    assert editor.to_blocks()[1]["s"] == [[6, 21, "n:a"]]

    # ">>" asks for a note; the choice replaces ">>" and the typed filter.
    buffer.insert_at_cursor(" >")
    buffer.insert_at_cursor(">")
    assert editor.link_start is not None
    buffer.insert_at_cursor("ein")
    assert editor.pending_link_query() == "ein"
    editor.finish_link("a", "Einkauf Samstag")
    line = editor.to_blocks()[1]
    assert line["x"] == "siehe Einkauf Samstag! Einkauf Samstag ", line
    assert line["s"] == [[6, 21, "n:a"], [23, 38, "n:a"]], line

    # Esc keeps ">>" as plain text.
    buffer.insert_at_cursor(">>")
    editor.finish_link(None)
    assert editor.to_blocks()[1]["x"].endswith(" >>")


def test_headings():
    """694eaa2d, the same as in Android's LinksAndTagsTest."""
    def note(note_id, title, *headings, when=1, **data):
        return {"id": note_id, "data": {"modified": when, "body": [{"t": "title", "x": title}, *({"t": kind, "x": text} for kind, text in headings)], **data}}
    notes = [note("r", "Reise", ("heading", "Vorbereitung"), ("subheading", "Packliste"), ("heading", "Packliste"), ("body", "Packen"), when=3),
             note("g", "Garten", ("heading", "Packen der Beete"), when=2), note("w", "Weg", ("heading", "Packen"), trashed=1), note("e", "Geheim", ("heading", "Packliste"), enc="x")]

    def found(query):
        return [(n["id"], heading) for n, heading in model.heading_choices(notes, query)]
    assert found("pack") == [("r", "Packliste"), ("g", "Packen der Beete")] and found("p") == [] == found("")
    assert found("rei#") == [("r", "Vorbereitung"), ("r", "Packliste")] and found("Reise#pack") == [("r", "Packliste")]

    editor = NoteEditor()
    editor.note_title = {"r": "Reise"}.get
    editor.load_blocks([{"t": "title", "x": "Plan"}, {"t": "body", "x": "siehe "}])
    editor.buffer.place_cursor(editor.buffer.get_end_iter())
    for text in (">", ">", "pack"):
        editor.buffer.insert_at_cursor(text)
    editor.finish_link("r", "Reise", "Packliste")
    saved = editor.to_blocks()
    assert saved[1] == {"t": "body", "x": "siehe Reise › Packliste ", "s": [[6, 23, "n:r"], [6, 23, "nh:Packliste"]]}, saved[1]
    # The title stays current, the heading with it; typing behind it does not make it longer.
    editor.note_title = {"r": "Radreise"}.get
    editor.load_blocks(saved)
    editor.buffer.place_cursor(editor.buffer.get_iter_at_offset(editor.buffer.get_char_count() - 1))
    editor.buffer.insert_at_cursor("!")
    assert editor.to_blocks()[1] == {"t": "body", "x": "siehe Radreise › Packliste! ", "s": [[6, 26, "n:r"], [6, 26, "nh:Packliste"]]}, editor.to_blocks()[1]
    editor.load_blocks([{"t": "title", "x": "Plan"}, {"t": "body", "x": "Radreise", "s": [[0, 8, "n:r"]]}])
    assert editor.to_blocks()[1]["s"] == [[0, 8, "n:r"]]
    assert "underline='single'" in report.block_markup(saved[1])


def test_web_address_after_image():
    """02.10.: with a photo above, the last letter was not part of the link."""
    editor = NoteEditor()
    editor.load_blocks([{"t": "title", "x": "Kameratest"}, {"t": "image", "f": None},
                        {"t": "divider"}, {"t": "body", "x": "http://exampleserver.lisoftware.de"}])
    buffer = editor.buffer
    tag = buffer.get_tag_table().lookup("link")
    start = buffer.get_iter_at_line(3)[1]
    assert start.starts_tag(tag)
    end = start.copy()
    end.forward_to_tag_toggle(tag)
    assert buffer.get_text(start, end, False) == "http://exampleserver.lisoftware.de"


if __name__ == "__main__":
    test_model()
    test_editor()
    test_headings()
    test_web_address_after_image()
    print("ok – Notizen verlinken")
