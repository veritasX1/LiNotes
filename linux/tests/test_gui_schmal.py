"""Ein schmales Fenster zeigt jede Ansicht ganz, und alle Knöpfe bleiben erreichbar. Echtes Fenster, erfundene Daten, kein Server:
python3 tests/test_gui_schmal.py [--shots DIR]"""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Adw, Gio, Gtk, pause, shot, text  # noqa: E402
from linotes import application, sync  # noqa: E402

LANGUAGE = os.environ["LINOTES_LANGUAGE"]
LONG = "Herbstfest der Kleingartenanlage Sonnenschein"


def main():
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    note = engine.put("note", text(LONG, "Kuchen und Girlanden"))
    shopping = engine.put("list", {"name": LONG, "kind": "shopping"})
    board = engine.put("board", {"name": LONG})
    engine.put("column", {"board": board["id"], "name": "Offen", "pos": 1})
    plan = engine.put("plan", {"title": LONG, "name": LONG})
    engine.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    pause(1)
    found = []
    named = ("compose", "format_button", "checklist_button", "table_button", "photo_button", "attach_button", "record_button", "lock_button",
             "share_button", "view_toggle", "sort_button", "delete_button")
    window.compose = window.note_tools.get_first_child()
    actions = {"checklist_button": "checklist", "table_button": "insert-table", "photo_button": "insert-photo", "attach_button": "attach-file",
               "record_button": "record-audio", "lock_button": "lock-button", "share_button": "share-note", "view_toggle": "gallery-view",
               "delete_button": "delete-note"}

    def in_menu(menu):
        out = set()
        for i in range(menu.get_n_items()):
            action = menu.get_item_attribute_value(i, "action", None)
            out |= {action.get_string().removeprefix("win.")} if action else set()
            for link in ("section", "submenu"):
                inside = menu.get_item_link(i, link)
                out |= in_menu(inside) if inside else set()
        return out

    def look(what, width, big, name=None):
        need = window.toasts.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        assert window.get_width() == width, (window.get_width(), width)
        if need > width:
            found.append((what, width, big, need))
        if name:
            shot(window, name)

    def reachable(width, big):
        """Every tool is in the header, or in the menu at its end, never in both or in neither."""
        menu = in_menu(window.overflow_menu()) if window.overflow_button.get_mapped() else set()
        assert all(window.lookup_action(action) for action in menu), menu
        for name in named:
            button = getattr(window, name)
            _ok, box = button.compute_bounds(window)
            shown = button.get_mapped()
            if shown and (box.get_x() < 0 or box.get_x() + box.get_width() > width) or shown == (actions.get(name, "sort-notes" if name == "sort_button" else "-") in menu):
                found.append(("Knopf", name, width, big, shown, round(box.get_x())))

    for big in (1, 1.5):
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", int(96 * 1024 * big))
        for width in (360, 420, 560, 671, 700, 1180, 360) if LANGUAGE == "de" else (360, 560, 671):          # and back again
            window.set_default_size(width, 640)
            pause(0.7)
            window.select("all")
            window.show_list_narrow()
            pause(0.5)
            look("Liste", width, big, f"schmal-{LANGUAGE}-{width}-{big}-liste")
            reachable(width, big)
            window.open_note(note["id"])
            window.show_note_narrow()
            pause(0.5)
            look("Notiz", width, big, f"schmal-{LANGUAGE}-{width}-{big}-notiz")
            reachable(width, big)
            assert window.back_button.get_mapped() == window.narrow
            for key, obj in (("list", shopping), ("board", board), ("plan", plan)):
                window.select(f"{key}:{obj['id']}")
                pause(0.5)
                look(key, width, big, f"schmal-{LANGUAGE}-{width}-{big}-{key}")
                assert not window.note_tools.get_mapped() and not window.overflow_button.get_mapped(), key
    # the menu opens, and what was written there happens
    window.select("all")
    window.open_note(note["id"])
    window.show_note_narrow()
    window.overflow_button.popup()
    pause(0.8)
    assert window.overflow_button.get_popover().get_mapped()
    window.overflow_button.popdown()
    window.activate_action("win.checklist")
    pause(0.3)
    window.note_pane.editor.flush()
    pause(0.3)
    assert "check" in str(window.sync.get(note["id"])["data"]), window.sync.get(note["id"])["data"]
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    window.overflow_button.popup()
    pause(0.5)
    shot(window, f"schmal-dunkel-{LANGUAGE}")
    print(*found, sep="\n")
    assert not found
    assert not SWALLOWED, SWALLOWED
    if LANGUAGE == "de":          # other languages, other lengths
        for other in ("en", "fr"):
            subprocess.run([sys.executable, *sys.argv], env=dict(os.environ, LINOTES_LANGUAGE=other), check=True, timeout=120)
    print("ALLES OK", LANGUAGE, flush=True)
    os._exit(0)


main()
