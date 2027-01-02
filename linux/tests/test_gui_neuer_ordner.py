"""Beim Verschieben einer Notiz gleich einen neuen Ordner anlegen (Karte f39f064f). Echtes Fenster, erfundene Daten, kein Server:
python3 tests/test_gui_neuer_ordner.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, text, until, visible_texts, widgets  # noqa: E402
from linotes import application, model, sync  # noqa: E402


def main():
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    home_id = model.default_private_folder(engine.user_id)
    engine.put("folder", {"name": "Notizen", "order": 1}, object_id=home_id)
    note = engine.put("note", {**text("Zwetschgenkuchen", "Mehl, Zucker"), "folder": home_id})["id"]
    engine.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    pause(1)

    def buttons():
        return {w.get_label(): w for w in widgets(window.get_visible_dialog()) if isinstance(w, Gtk.Button) and w.get_label() and w.get_mapped()}

    def press(label):
        """The real button, as a click does it."""
        until(lambda: window.get_visible_dialog() and label in buttons(), f"Knopf {label}")
        buttons()[label].emit("clicked")

    def name_it(name, button):
        until(lambda: window.get_visible_dialog() and "Erstellen" in buttons(), "Frage nach dem Namen")
        pause(0.5)
        entry = next(w for w in widgets(window.get_visible_dialog()) if isinstance(w, Gtk.Entry))
        entry.set_text(name)
        press(button)
        until(lambda: window.get_visible_dialog() is None, "Dialog zu")
        pause(0.3)

    def folders():
        return sorted(f["data"].get("name", "") for f in engine.objects("folder"))

    def place():
        folder = engine.get(engine.get(note)["data"].get("folder"))
        return folder and folder["data"].get("name")

    first, home = folders(), place()

    # Nowhere else to go yet: it asks for the name at once instead of doing nothing.
    assert (first, home) == (["Notizen"], "Notizen")
    window.move_note(note)
    name_it("Kuchen", "Abbrechen")
    assert folders() == first and place() == home, folders()
    window.move_note(note)
    name_it("   ", "Erstellen")
    assert folders() == first and place() == home, folders()
    window.move_note(note)
    name_it("Kuchen", "Erstellen")
    until(lambda: place() == "Kuchen", "im neuen Ordner")
    until(lambda: "Nach „Kuchen“ verschoben" in visible_texts(window), "Hinweis")
    assert "Kuchen" in [t for t in visible_texts(window)], "Seitenleiste"

    # With other folders: a button of its own, and the choice still works.
    window.move_note(note)
    until(lambda: window.get_visible_dialog() and "Neuer Ordner …" in buttons(), "Eintrag")
    shot(window, "verschieben")
    press("Neuer Ordner …")
    until(lambda: window.get_visible_dialog() and "Erstellen" in buttons(), "Frage nach dem Namen")
    shot(window, "neuer-ordner")
    name_it("Backen & Kochen", "Erstellen")
    until(lambda: place() == "Backen & Kochen", "im zweiten neuen Ordner")
    new = engine.get(engine.get(note)["data"]["folder"])
    assert not new.get("share") and not new["data"].get("parent"), new
    window.move_note(note)
    press("Verschieben")
    until(lambda: place() in ("Kuchen", home), "gewählter Ordner")
    before = folders()

    # Someone else's shared note: no such button, no folder left over, and never silence.
    theirs = {"id": "fremd", "kind": "note", "share": "s1", "space": "shared", "owner": 99, "deleted": False, "version": 1, "updated": 0, "updated_by": 99,
              "data": text("Von Bernd", "Hallo")}
    with engine.lock:
        engine.plain["fremd"] = theirs
    window.move_note("fremd")
    until(lambda: window.get_visible_dialog() and "Verschieben" in buttons(), "Dialog")
    assert "Neuer Ordner …" not in buttons(), list(buttons())
    press("Abbrechen")
    until(lambda: window.get_visible_dialog() is None, "Dialog zu")
    hidden = {f["id"]: f for f in engine.objects("folder")}
    with engine.lock:
        for key in hidden:
            engine.plain.pop(key)
    window.move_note("fremd")
    until(lambda: any(t and t.startswith("Nur wer die Notiz erstellt hat") for t in visible_texts(window)), "Hinweis statt Stille")
    assert window.get_visible_dialog() is None
    with engine.lock:
        engine.plain.update(hidden)
    assert folders() == before, folders()
    assert not SWALLOWED, SWALLOWED
    print("ALLES OK", flush=True)
    os._exit(0)


main()
