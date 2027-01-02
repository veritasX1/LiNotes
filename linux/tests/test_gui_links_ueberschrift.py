"""Links auf Überschriften (Karte 694eaa2d) im echten Fenster, erfundener Text: python3 tests/test_gui_links_ueberschrift.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, until, widgets  # noqa: E402
from gi.repository import Gdk  # noqa: E402
from linotes import application, model, sync  # noqa: E402


def b(kind, text="", folded=False):
    return {"t": kind, "x": text, **({"z": True} if folded else {})}


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    folder = model.default_private_folder(first.user_id)

    def put(when, *body, **more):
        return first.put("note", {"folder": folder, "created": when, "modified": when, "body": list(body), **more}, notify=False)["id"]
    trip = put(7, b("title", "Reise"), *[b("body", f"Zeile {n}") for n in range(40)], b("heading", "Vorbereitung", True), b("body", "Text"), b("subheading", "Packliste"), b("body", "Flickzeug"))
    put(6, b("title", "Garten"), b("heading", "Packen der Beete"))
    put(5, b("title", "Packen"), b("body", "ohne Überschrift"))
    plan = put(4, b("title", "Plan"), b("body", "siehe "))
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")
    pause(1.5)
    window.open_note(plan)
    pause(0.5)
    editor = window.note_pane.editor
    buffer = editor.buffer
    buffer.place_cursor(buffer.get_end_iter())
    for text in (">", ">", "pack"):
        buffer.insert_at_cursor(text)
        pause(0.2)
    labels = lambda: [w.get_label() for popover in widgets(editor) if isinstance(popover, Gtk.Popover) and popover.get_mapped()          # noqa: E731
                      for w in widgets(popover) if isinstance(w, Gtk.Label)]
    until(lambda: "Packliste" in labels(), "Auswahl")
    assert labels() == ["Packen", "Notizen", "Packliste", "Reise", "Packen der Beete", "Garten"], labels()
    shot(window, "links-ueberschrift")
    assert editor.link_keys(Gdk.KEY_Down) and editor.link_keys(Gdk.KEY_Return)
    pause(0.3)
    editor.flush()
    assert engine_body(window, plan)[1]["x"].startswith("siehe Reise › Packliste") and [s[2] for s in engine_body(window, plan)[1]["s"]] == [f"n:{trip}", "nh:Packliste"]

    # a click leads there, into the collapsed section
    at = editor.get_iter_location(buffer.get_iter_at_offset(buffer.get_text(*buffer.get_bounds(), True).index("Packliste") + 2))
    x, y = editor.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, at.x + 2, at.y + at.height // 2)
    assert editor.link_at(x, y) == f"n:{trip}" and editor.heading_at(x, y) == "Packliste"
    editor.emit("open-note", trip, editor.heading_at(x, y))
    scroll = editor.get_ancestor(Gtk.ScrolledWindow).get_vadjustment()
    at_end = lambda: scroll.get_value() > 200 and scroll.get_value() >= scroll.get_upper() - scroll.get_page_size() - 1          # noqa: E731
    until(at_end, "zur Überschrift gerollt, die lange Notiz war eben noch nicht vermessen")
    pause(0.5)
    assert at_end(), (scroll.get_value(), scroll.get_upper())
    blocks = editor.to_blocks()
    assert window.current_note == trip and blocks[editor.current_line()]["x"] == "Packliste" and not any(block.get("z") for block in blocks)
    shot(window, "links-ueberschrift-ziel")

    # renamed since: the note opens and says so
    said = []
    window.toast = lambda text, *_more: said.append(text)
    window.open_linked_note(trip, "Gibt es nicht")
    assert window.current_note == trip and said == ["Die Überschrift „Gibt es nicht“ gibt es in dieser Notiz nicht mehr."], said
    window.open_linked_note(plan, "")
    assert window.current_note == plan and len(said) == 1
    if app.sync.save_timer:
        app.sync.save_timer.cancel()
    assert not SWALLOWED, SWALLOWED


def engine_body(window, note_id):
    return window.sync.get(note_id)["data"]["body"]


if __name__ == "__main__":
    main()
    print("ALLES OK")
