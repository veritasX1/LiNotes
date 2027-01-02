"""Gliederung (Karte 4855958f) und alternative Titel (40fa387d) im echten Fenster, erfundener Text:
python3 tests/test_gui_gliederung.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, until, visible_texts, widgets  # noqa: E402
from linotes import application, model, sync  # noqa: E402


def b(kind, text="", folded=False):
    return {"t": kind, "x": text, **({"z": True} if folded else {})}


NOTE = [b("title", "Reise"), b("body", "Vorwort"), b("heading", "Anreise", True), b("body", "Zug"), b("subheading", "Umstieg", True), b("body", "Gleis 4"),
        b("heading", ""), b("heading", "Unterkunft"), b("body", "Pension"), b("subheading", "Zimmer"), b("body", "Nummer 7"), b("heading", "Rückreise"), b("body", "Bus")]
LONG = [b("body", f"Zeile {n}") for n in range(40)]


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    folder = model.default_private_folder(first.user_id)
    note = first.put("note", {"folder": folder, "created": 5, "modified": 5, "body": NOTE + LONG + [b("heading", "Packliste")] + LONG}, notify=False)["id"]
    plain = first.put("note", {"folder": folder, "created": 4, "modified": 4, "body": [b("title", "Nur ein Titel"), b("body", "Text")]}, notify=False)["id"]
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")
    pause(1.5)
    window.open_note(plain)
    editor = window.note_pane.editor
    assert editor.outline() == [], "nur ein Titel ist keine Gliederung"
    window.open_note(note)
    pause(0.5)
    texts = lambda: [(block["t"], block["x"]) for block in editor.to_blocks()]          # noqa: E731
    folded = lambda: [block["x"] for block in editor.to_blocks() if block.get("z")]          # noqa: E731
    before = texts()
    assert [(rank, text) for _l, rank, text in editor.outline()] == [(0, "Reise"), (1, "Anreise"), (2, "Umstieg"), (1, "Unterkunft"), (2, "Zimmer"),
                                                                     (1, "Rückreise"), (1, "Packliste")]
    # Folding below a folded section takes the right one (it did not on Android).
    line = next(line for line, _r, text in editor.outline() if text == "Unterkunft")
    editor.toggle_fold(line)
    assert folded() == ["Anreise", "Umstieg", "Unterkunft"] and texts() == before
    editor.toggle_fold(line)
    # By the dialog to a heading far below: at the top of the window.
    engine.set_pro_features(True)
    dialog = window.show_outline()
    pause(1)
    assert [t for t in visible_texts(dialog) if t in ("Umstieg", "Packliste")] == ["Umstieg", "Packliste"]
    shot(window, "gliederung")
    rows = next(w for w in widgets(dialog) if isinstance(w, Gtk.ListBox))
    rows.emit("row-activated", rows.get_row_at_index(6))
    scroll = editor.get_ancestor(Gtk.ScrolledWindow)
    target = next(line for line, _r, text in editor.outline() if text == "Packliste")

    def top():
        place = editor.get_iter_location(editor.buffer.get_iter_at_line(target)[1])
        _x, y = editor.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, place.x, place.y)
        return editor.translate_coordinates(scroll, 0, y)[1]
    until(lambda: 0 <= top() <= 40, "Überschrift oben")
    pause(0.8)
    assert 0 <= top() <= 40, top()
    shot(window, "gliederung-ziel")
    assert editor.buffer.get_iter_at_mark(editor.buffer.get_insert()).get_line() == target and texts() == before and folded() == ["Anreise", "Umstieg"]
    # Inside a folded section: that one opens, its own stays folded.
    editor.show_heading(next(line for line, _r, text in editor.outline() if text == "Umstieg"))
    pause(0.3)
    assert folded() == ["Umstieg"] and texts() == before
    editor.flush()

    # Other names: asked, kept, found, gone again; a copy has none.
    def answer(text):
        window.ask_aliases()
        entries = lambda: [w for w in widgets(window) if isinstance(w, Gtk.Entry) and w.get_mapped() and w.get_placeholder_text() == "z. B. Einkauf, Vorräte"]          # noqa: E731
        until(entries, "Frage nach den Titeln")
        pause(0.3)
        entry = entries()[0]
        was = entry.get_text()
        entry.set_text(text)
        next(w for w in widgets(window) if isinstance(w, Gtk.Button) and w.get_mapped() and w.get_label() == "Sichern").emit("clicked")
        pause(0.5)
        return was
    assert answer("Urlaub, Ferien, urlaub") == ""
    assert engine.get(note)["data"]["aliases"] == ["Urlaub", "Ferien"] and model.note_title(engine.get(note)) == "Reise"
    window.note_list.search.set_text("ferien")
    until(lambda: "Reise" in visible_texts(window.note_list) and "Nur ein Titel" not in visible_texts(window.note_list), "gefunden")
    window.note_list.search.set_text("")
    pause(0.5)
    window.open_note(note)
    window.duplicate(note)
    copy = engine.get(window.current_note)
    assert copy["id"] != note and "aliases" not in copy["data"]
    window.open_note(note)
    assert answer("") == "Urlaub, Ferien" and "aliases" not in engine.get(note)["data"]
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")
