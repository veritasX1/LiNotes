"""„Verlinkt von“ unter der Notiz (a4cbb82d) und Tags mit Ebenen in der Seitenleiste (3644f8a0).
Echtes Fenster, erfundener Text: python3 tests/test_gui_verlinkt.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, until, visible_texts, widgets  # noqa: E402
from linotes import application, model, sync  # noqa: E402


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    now = model.now()

    def note(title, text="", link=None, ago=0):
        body = [{"t": "title", "x": title}, {"t": "body", "x": text, **({"s": [[0, len(text), "n:" + link]]} if link else {})}]
        return engine.put("note", {"folder": model.default_private_folder(engine.user_id), "created": now, "modified": now - ago, "body": body})["id"]
    target = note("Gartenplan", "Beete und Wege #projekt/garten")
    shopping = note("Einkauf", "Gartenplan", target, 60)
    note("Wochenplan", "Gartenplan", target, 9 * 86400)
    note("Bericht", "#projekt/garten/bericht")
    note("Anderes", "#projekte")
    until(lambda: len(engine.objects("note")) == 5, "Notizen da")
    pause(1)
    window.open_note(target)
    pane = window.note_pane
    until(lambda: pane.linked_from.get_mapped(), "Verlinkt von")
    names = [t for t in visible_texts(pane.linked_from) if t in ("Einkauf", "Wochenplan", "Anderes", "Bericht")]
    assert names == ["Einkauf", "Wochenplan"], names
    window.sidebar.pin_tags(True)
    pause(0.6)
    chips = [w for w in widgets(window.sidebar.tags_box) if isinstance(w, Gtk.ToggleButton)]
    assert [c.get_label() for c in chips] == ["#projekt", "#projekt/garten", "#projekt/garten/bericht", "#projekte"], [c.get_label() for c in chips]
    shot(window, "verlinkt")
    chips[0].set_active(True)
    pause(0.5)
    shown = {t for t in visible_texts(window.note_list)}
    assert {"Gartenplan", "Bericht"} <= shown and not {"Einkauf", "Anderes"} & shown, shown
    chips = [w for w in widgets(window.sidebar.tags_box) if isinstance(w, Gtk.ToggleButton)]
    chips[0].set_active(False)
    pause(0.5)
    window.open_note(target)
    # The link goes: so does the line.
    data = engine.get(shopping)["data"]
    engine.put("note", dict(data, body=[data["body"][0], {"t": "body", "x": "Gartenplan"}]), None, shopping)
    until(lambda: "Einkauf" not in visible_texts(pane.linked_from), "nicht mehr verlinkt")
    button = next(w for w in widgets(pane.linked_from) if isinstance(w, Gtk.Button))
    button.emit("clicked")
    until(lambda: window.current_note != target, "ein Klick öffnet sie")
    pause(0.5)
    assert model.note_title(engine.get(window.current_note)) == "Wochenplan" and not pane.linked_from.get_visible()
    if engine.save_timer:
        engine.save_timer.cancel()
    assert not SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")
