"""„Heute“ in der Seitenleiste (Karte 34ea608b). Echtes Fenster, erfundener Text: python3 tests/test_gui_heute.py [--shots DIR]"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, until, visible_texts  # noqa: E402
from linotes import application, model, sync, vault  # noqa: E402


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    until(lambda: any(r.key.startswith("board:") for r in rows(window)), "Ordner, Liste und Board zum Anfang")
    pause(0.5)
    days = lambda: [n for n in engine.objects("note") if n["data"].get("day")]          # noqa: E731
    row = window.sidebar.list.get_row_at_index(0)
    assert row.key == "today" and not row.get_selectable() and row.get_activatable()
    # Passing over it with the arrow keys makes nothing, Enter does.
    listbox = window.sidebar.list
    listbox.get_row_at_index(1).grab_focus()
    listbox.emit("move-cursor", Gtk.MovementStep.DISPLAY_LINES, -1, False, False)          # the arrow key
    pause(0.3)
    assert window.get_focus() is listbox.get_row_at_index(0), window.get_focus()
    assert not engine.objects("note") and window.sidebar.selected_key == "all"
    window.sidebar.list.emit("activate-cursor-row")          # what Enter does
    until(lambda: len(days()) == 1, "Notiz für heute")
    today = datetime.date.today()
    note = days()[0]
    assert note["id"] == model.day_id(today, engine.user_id) and str(today.year) in model.note_title(note)
    assert window.current_note == note["id"] and note["data"]["folder"] == model.default_private_folder(engine.user_id)
    assert window.sidebar.selected_key == "all"
    pause(1)
    buffer = window.note_pane.editor.get_buffer()
    assert buffer.get_iter_at_mark(buffer.get_insert()).get_line() == 1, "geschrieben wird unter dem Titel"
    shot(window, "heute")
    # Another title, from a board, and even left untouched: the same one again.
    engine.update(note["id"], body=[{"t": "title", "x": "Silvester"}])
    window.sidebar.select(next(r.key for r in rows(window) if r.key.startswith("board:")))
    window.lookup_action("today").activate(None)
    pause(0.3)
    assert len(days()) == 1 and window.current_note == note["id"] and window.stack.get_visible_child_name() == "notes"
    # A copy is not the note of the day.
    window.duplicate(note["id"])
    assert len(days()) == 1 and len(engine.objects("note")) == 2
    # Another folder, by its menu.
    diary = engine.put("folder", {"name": "Tagebuch", "order": 5})["id"]
    window.menu_target = diary
    window.keep_days_here()
    assert engine.settings()["day_folder"] == diary
    later = lambda n: datetime.datetime.combine(today + datetime.timedelta(n), datetime.time(9))          # noqa: E731
    window.open_today(later(0))
    assert len(days()) == 1, "die von heute bleibt, wo sie ist"
    window.open_today(later(1))
    assert engine.get(window.current_note)["data"]["folder"] == diary
    # In the trash: a new one with an id of its own. Locked: still the one.
    engine.update(note["id"], trashed=1)
    window.open_today(later(0))
    assert window.current_note not in (note["id"], None) and engine.get(window.current_note)["data"]["day"] == today.isoformat()
    locked = window.current_note
    data = dict(engine.get(locked)["data"])
    data["enc"] = vault.seal(os.urandom(32), {"body": data.pop("body")})
    engine.put("note", data, None, locked)
    before = len(engine.objects("note"))
    window.open_today(later(0))
    assert window.current_note == locked and len(engine.objects("note")) == before
    # The folder is gone: back to my own one.
    engine.delete(diary)
    window.open_today(later(2))
    assert engine.get(window.current_note)["data"]["folder"] == model.default_private_folder(engine.user_id)
    window.menu_target = model.default_private_folder(engine.user_id)
    window.keep_days_here()
    assert "day_folder" not in engine.settings()
    assert "Heute" in visible_texts(window.sidebar)
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED


def rows(window):
    found, n = [], 0
    while (row := window.sidebar.list.get_row_at_index(n)) is not None:
        found.append(row)
        n += 1
    return found


if __name__ == "__main__":
    main()
    print("ALLES OK")
