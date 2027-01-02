"""Lesezeichen (Karte 8e7f3e21) im echten Fenster, erfundener Text: python3 tests/test_gui_lesezeichen.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, until, widgets  # noqa: E402
from gi.repository import Adw  # noqa: E402
from linotes import application, marks, model, sync  # noqa: E402


def b(kind, text="", folded=False):
    return {"t": kind, "x": text, **({"z": True} if folded else {})}


TRIP = [b("title", "Reise"), b("body", "Vorwort"), b("heading", "Anreise", True), b("body", "Zug"), b("subheading", "Umstieg"), b("body", "Gleis 4"), b("heading", "Rückreise"),
        b("body", "Bus")] + [b("body", f"Zeile {n}") for n in range(40)] + [b("heading", "Packliste"), b("heading", "Anreise"), b("body", "Ende")]


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    folder = model.default_private_folder(first.user_id)
    put = lambda title, body=(), **more: first.put("note", {"folder": folder, "created": 5, "modified": 5, "body": [b("title", title), *body], **more}, notify=False)["id"]          # noqa: E731
    trip = first.put("note", {"folder": folder, "created": 6, "modified": 6, "body": TRIP}, notify=False)["id"]
    shopping, secret = put("Einkauf", [b("body", "Zugticket")]), put("Verstecktes", [b("heading", "Geheimer Teil"), b("body", "Text")])
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    rows = lambda: [row for n in range(60) if (row := window.sidebar.list.get_row_at_index(n)) is not None and row.key.startswith("mark:")]          # noqa: E731
    names = lambda: [row.get_tooltip_text() for row in rows()]          # noqa: E731
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")
    pause(1.5)
    assert rows() == [] and window.sidebar.list.get_row_at_index(0).key == "today", "ohne Lesezeichen kein Bereich"

    # a note, two headings, a search
    window.open_note(trip)
    pause(0.3)
    window.activate_action("win.mark-note")
    assert names() == ["Reise"]
    assert [text for _rank, text in window.headings_to_mark()] == ["Anreise", "Umstieg", "Rückreise", "Packliste"], "gleiche Überschriften nur einmal"
    for place in (1, 3):
        dialog = window.ask_mark_heading()
        pause(0.8)
        if place == 3:
            shot(window, "lesezeichen-ueberschrift")
        listbox = next(w for w in widgets(dialog) if isinstance(w, Gtk.ListBox))
        listbox.emit("row-activated", listbox.get_row_at_index(place))
        pause(0.5)
    search = window.note_list.search
    assert not window.note_list.mark_search.get_visible()
    search.set_text("zug")
    until(window.note_list.mark_search.get_visible, "Knopf unter dem Suchfeld")
    window.note_list.mark_search.emit("clicked")
    assert names() == ["Reise", "Umstieg", "Packliste", "zug"]
    pause(0.5)
    shot(window, "lesezeichen")
    assert window.note_list.mark_search.measure(Gtk.Orientation.HORIZONTAL, -1)[0] < 200, "der Knopf macht die Liste breiter"
    search.set_text("")
    until(lambda: not window.note_list.mark_search.get_visible(), "Knopf wieder weg")

    # they lead there; the collapsed section around the heading opens
    click = lambda place: window.sidebar.list.emit("row-activated", rows()[place])          # noqa: E731
    line = lambda: window.note_pane.editor.current_line()          # noqa: E731
    window.open_note(shopping)
    click(1)
    pause(0.5)
    assert window.current_note == trip and line() == 4 and not any(block.get("z") for block in window.note_pane.editor.to_blocks())
    window.select("trash")
    click(2)
    pause(0.8)
    assert window.current_note == trip and TRIP[line()]["x"] == "Packliste"
    click(3)
    until(lambda: search.get_text() == "zug" and window.note_list.heading.get_label() == "Suche: zug", "Suche")
    assert {note["id"] for note in window.note_list.shown_notes} == {trip, shopping}
    search.set_text("")
    pause(0.5)
    # renamed since: the note all the same
    engine.set_marks([*engine.marks(), marks.heading(trip, "Gibt es nicht mehr"), marks.search("Bus", "folder:weg")])
    window.sidebar.refresh()
    window.open_note(shopping)
    click(4)
    assert window.current_note == trip
    click(5)
    until(lambda: search.get_text() == "Bus" and window.current_key == "all", "Suche überall, der Ordner ist weg")
    search.set_text("")

    # moving and removing
    window.menu_mark = window.sidebar.marks[3]
    window.move_mark(-1)
    assert names()[:4] == ["Reise", "Umstieg", "zug", "Packliste"]
    window.activate_action("win.mark-remove")
    assert names()[:3] == ["Reise", "Umstieg", "Packliste"]

    # in the trash: not to be seen, and there again afterwards
    window.open_note(trip)
    note = engine.get(trip)
    engine.put("note", dict(note["data"], trashed=1), None, trip)
    window.sidebar.refresh()
    assert names() == ["Bus"]
    engine.put("note", note["data"], None, trip)
    window.sidebar.refresh()
    assert len(names()) == 5

    # locking takes the headings away, the note stays
    engine.set_marks([marks.note(secret), marks.heading(secret, "Geheimer Teil"), marks.note(trip)])
    window.vault_key = os.urandom(32)
    window.with_vault = lambda done, *_more: done()
    window.open_note(secret)
    pause(0.3)
    window.toggle_lock()
    pause(0.5)
    assert engine.get(secret)["data"].get("enc") and engine.marks() == [marks.note(secret), marks.note(trip)]
    assert "Geheimer Teil" not in str(engine.settings()) and names() == ["Verstecktes", "Reise"]
    window.open_note(secret)
    assert window.headings_to_mark() == []

    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    Gtk.Settings.get_default().set_property("gtk-interface-color-scheme", Gtk.InterfaceColorScheme.DARK)          # as a dark desktop does
    pause(0.5)
    shot(window, "lesezeichen-dunkel")
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED, SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")
