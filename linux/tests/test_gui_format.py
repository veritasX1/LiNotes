"""Das Format-Menü „Aa“ öffnet sich auch, wenn es höher als der Bildschirm ist (Karte 374fa209), erfundener Text:
python3 tests/test_gui_format.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, until, widgets  # noqa: E402
from linotes import application, model, sync  # noqa: E402


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    note = first.put("note", {"folder": model.default_private_folder(first.user_id), "created": 5, "modified": 5,
                              "body": [{"t": "title", "x": "Ausflug"}]}, notify=False)["id"]
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")
    pause(1.5)
    window.open_note(note)
    pause(1)
    button = window.format_button
    menu = button.get_popover()
    menu.set_autohide(False)          # nobody touches this window, so it may not grab the pointer
    for pro in (False, True):
        app.sync.set_pro_features(pro)
        pause(0.5)
        button.popup()
        pause(1.5)
        height = window.get_native().get_surface().get_display().get_monitors().get_item(0).get_geometry().height
        print("Bildschirm", height, "Profi-Funktionen" if pro else "ab Werk", "offen" if menu.get_mapped() else "NICHT OFFEN", menu.get_height(), flush=True)
        assert menu.get_mapped() and menu.get_height() <= height, "das Format-Menü öffnet sich nicht"
        # its last entry can be reached
        scroller = next(w for w in widgets(menu) if isinstance(w, Gtk.ScrolledWindow)).get_vadjustment()
        assert scroller.get_page_size() + 1 >= scroller.get_upper() or scroller.get_page_size() >= 200
        button.popdown()
        pause(0.6)
    if app.sync.save_timer:
        app.sync.save_timer.cancel()
    assert not SWALLOWED, SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")
