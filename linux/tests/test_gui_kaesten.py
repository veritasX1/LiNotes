"""Hinweis-Kästen (Karte b51e91a0) im echten Fenster, erfundener Text: python3 tests/test_gui_kaesten.py [--shots DIR]"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SHOTS, SWALLOWED, Gio, Gtk, pause, shot, until, widgets  # noqa: E402
from gi.repository import Adw  # noqa: E402
from linotes import application, hints, model, report, sync  # noqa: E402


def b(kind, text="", folded=False):
    return {"t": kind, "x": text, **({"z": True} if folded else {})}


NOTE = [b("title", "Ausflug"), b("info", "Treffpunkt ist der Bahnhof, Gleis 4. Bitte kommt zehn Minuten früher, dann bleibt genug Zeit für die Fahrkarten und einen Kaffee."),
        b("info", "Der Zug fährt um 9:12 Uhr."), b("body", "Normaler Text dazwischen."), b("tip", "Eine kleine Flasche Wasser reicht."), b("warn", "Feste Schuhe anziehen."),
        b("ask", "Wer bringt die Karte mit?", True), b("ask", "Verstecktes in der Frage"), b("body", "Danach"), b("heading", "Rückweg"), b("info", "Eingerückt"), b("body", "Ende")]


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    note = first.put("note", {"folder": model.default_private_folder(first.user_id), "created": 5, "modified": 5, "body": NOTE}, notify=False)["id"]
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")
    pause(1.5)
    window.open_note(note)
    editor = window.note_pane.editor
    pause(0.8)
    shot(window, "kaesten-hell")
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    pause(0.8)
    shot(window, "kaesten-dunkel")
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)

    # a click on the sign of the question opens it, one beside the text of the others does nothing
    class Click:
        def set_state(self, _state):
            pass

    def click(line, across):
        place = editor.get_iter_location(editor.buffer.get_iter_at_line(line)[1])
        editor.on_click(Click(), 1, *editor.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, across, place.y + place.height // 2))
    click(6, editor.get_left_margin() + 36)
    assert not any(block.get("z") for block in editor.to_blocks())
    click(6, editor.get_left_margin() + 80)
    click(4, editor.get_left_margin() + 36)
    assert not any(block.get("z") for block in editor.to_blocks()), "ein Kasten aus einem Absatz klappt nicht ein"
    click(1, editor.get_left_margin() + 17)
    assert [n for n, block in enumerate(editor.to_blocks()) if block.get("z")] == [1]
    pause(0.4)
    shot(window, "kaesten-eingeklappt")

    # the choice in „Aa“
    window.set_default_size(760, 700)
    pause(1)          # a popover closes when its window changes size
    editor.buffer.place_cursor(editor.line_bounds(3)[0])
    found = [w for w in widgets(window) if isinstance(w, Gtk.MenuButton) and w.get_mapped() and isinstance(w.get_popover(), Gtk.Popover)
             and [x for x in widgets(w.get_popover()) if isinstance(x, Gtk.Label) and x.get_label() == hints.LABELS["warn"]]]
    menu = found[0].get_popover()
    menu.set_autohide(False)          # nobody touches this window, so it may not grab the pointer
    found[0].popup()
    until(lambda: menu.get_mapped() and menu.get_width() > 100, "Auswahl offen")
    if SHOTS:          # at once: later the popover hands out nothing any more
        inside, snapshot = menu.get_child(), Gtk.Snapshot()
        Gtk.WidgetPaintable(widget=inside).snapshot(snapshot, inside.get_width(), inside.get_height())
        if (node := snapshot.to_node()) is not None:
            menu.get_renderer().render_texture(node, None).save_to_png(os.path.join(SHOTS, "ln-kaesten-auswahl.png"))
    assert all(not x.get_layout().is_ellipsized() for x in widgets(menu) if isinstance(x, Gtk.Label))
    # with everything switched on it is taller than this screen: it has to open all the same
    found[0].popdown()
    app.sync.set_pro_features(True)
    pause(0.5)
    found[0].popup()
    until(menu.get_mapped, "auch mit Profi-Funktionen offen")
    pause(0.8)
    assert menu.get_mapped()
    label = next(x for x in widgets(menu) if isinstance(x, Gtk.Label) and x.get_label() == hints.LABELS["warn"])
    label.get_ancestor(Gtk.Button).emit("clicked")
    pause(0.3)
    assert editor.to_blocks()[3]["t"] == "warn"

    # at the end of the note, before anything is typed
    editor.buffer.place_cursor(editor.buffer.get_end_iter())
    editor.apply_paragraph("tip")
    editor.handle_return()
    pause(0.5)
    editor.scroll_to_mark(editor.buffer.get_insert(), 0, False, 0, 0)
    pause(0.5)
    shot(window, "kaesten-ende")

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "kasten.pdf")
        report.write_note_pdf(NOTE + [b("tip", f"Zeile {n}") for n in range(60)], path, "Ausflug")
        assert os.path.getsize(path) > 3000
        if "--shots" in sys.argv:
            os.system(f"pdftoppm -r 70 -png '{path}' '{sys.argv[sys.argv.index('--shots') + 1]}/kaesten-pdf'")
    assert not SWALLOWED, SWALLOWED
    print("ok – Hinweis-Kästen im Fenster")
    app.quit()


if __name__ == "__main__":
    main()
