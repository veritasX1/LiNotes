"""Verschieben, Teilen und Wiederherstellen fragen und melden, was mit einzeln Geteiltem geschieht (Karten b12a85f8, a764007c).
Echtes Fenster, erfundene Daten, kein Server: python3 tests/test_gui_einzeln_geteilt.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, text, until, visible_texts, widgets  # noqa: E402
from linotes import application, e2e, model, security_ui, sync  # noqa: E402

S1 = "Das hast du einzeln geteilt. Im Ordner „Team“ sieht es nur, wer auch den Ordner sieht."
S2 = "Notiz wiederhergestellt. Ihren Ordner gibt es nicht mehr, sie liegt jetzt in „Notizen“."
S3 = "In diesem Ordner hast du schon etwas einzeln geteilt. Wer den Ordner nicht sieht, kann es danach nicht mehr öffnen."


def main():
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    home_id = model.default_private_folder(engine.user_id)
    engine.put("folder", {"name": "Notizen", "order": 1}, object_id=home_id)
    engine.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window, engine = app.get_active_window(), app.sync
    me = engine.user_id
    pause(1)

    def share(share_id, target, members):
        """As if it had been set up with these people."""
        engine.share_keys[share_id] = e2e.new_key()
        with engine.lock:
            engine.plain[share_id] = {"id": share_id, "kind": "share", "share": share_id, "space": "shared", "owner": me, "deleted": False, "version": 1,
                                      "updated": 0, "updated_by": me, "data": {"keys": {str(uid): {} for uid in [me] + members}, "target": target}}

    share("s-team", "team", [71])
    share("s-note", "kuchen", [72])
    team = engine.put("folder", {"name": "Team", "order": 2}, "s-team", object_id="team")["id"]
    own = engine.put("folder", {"name": "Haushalt", "order": 3}, object_id="haushalt")["id"]
    note = engine.put("note", {**text("Zwetschgenkuchen", "Mehl"), "folder": home_id}, "s-note", object_id="kuchen")["id"]
    window.refresh_all()
    pause(0.5)

    def buttons():
        return {w.get_label(): w for w in widgets(window.get_visible_dialog()) if isinstance(w, Gtk.Button) and w.get_label() and w.get_mapped()}

    def asked(sentence, button):
        until(lambda: window.get_visible_dialog() and sentence in visible_texts(window.get_visible_dialog()) and button in buttons(), sentence)
        pause(0.4)

    def press(label):
        buttons()[label].emit("clicked")
        until(lambda: window.get_visible_dialog() is None, "Dialog zu")
        pause(0.4)

    def place():
        found = engine.get(note)
        return found["data"].get("folder"), found.get("share")

    # Into an own folder: no question, and it stays shared.
    window.move_note_to(note, own)
    until(lambda: place() == (own, "s-note"), "im eigenen Ordner, weiter geteilt")
    assert window.get_visible_dialog() is None
    # The folder goes into one that somebody else sees: asked first.
    window.move_object_to(own, team)
    asked(S3, "Verschieben")
    shot(window, "ordner-verschieben")
    press("Abbrechen")
    assert engine.get(own).get("share") is None and place() == (own, "s-note")
    # A list, a board and a plan that are shared on their own: the same words.
    for kind in ("list", "board", "plan"):
        share(f"s-{kind}", kind, [72])
        engine.put(kind, {"name": "Putzplan"}, f"s-{kind}", object_id=kind)
        window.move_object_to(kind, own)
        until(lambda kind=kind: engine.get(kind)["data"].get("folder") == own, f"{kind} im eigenen Ordner")
        assert window.get_visible_dialog() is None and engine.get(kind)["share"] == f"s-{kind}", kind
        window.move_object_to(kind, team)
        asked(S1, "Verschieben")
        press("Abbrechen")
        assert engine.get(kind)["share"] == f"s-{kind}", kind
        window.move_object_to(kind, team)
        asked(S1, "Verschieben")
        press("Verschieben")
        until(lambda kind=kind: engine.get(kind)["share"] == "s-team" and engine.get(kind)["data"]["folder"] == team, f"{kind} im geteilten Ordner")
    # The note itself: asked first, and only „Verschieben“ does it.
    window.move_note_to(note, team)
    asked(S1, "Verschieben")
    shot(window, "notiz-verschieben")
    press("Abbrechen")
    assert place() == (own, "s-note")
    # Sharing the folder: the question lies over the choice of people.
    people = {"id": 71, "name": "Max Mustermann", "username": "max"}
    others, state, security_ui.other_users, security_ui.verified_state = security_ui.other_users, security_ui.verified_state, lambda _s: [people], lambda _s, _u: "verified"
    calls, real = [], engine.set_sharing
    engine.set_sharing = lambda *args: calls.append(args)
    dialog = security_ui.ShareDialog(window, engine.get(own))
    dialog.present(window)
    pause(0.5)
    dialog.checks[71].set_active(True)
    dialog.apply()
    asked(S3, "Trotzdem übernehmen")
    shot(window, "ordner-teilen")
    buttons()["Abbrechen"].emit("clicked")
    until(lambda: window.get_visible_dialog() is dialog, "Auswahl bleibt offen")
    pause(0.4)
    assert not calls and dialog.checks[71].get_active()
    dialog.apply()
    asked(S3, "Trotzdem übernehmen")
    buttons()["Trotzdem übernehmen"].emit("clicked")
    until(lambda: calls == [(own, [71])], "geteilt")
    until(lambda: window.get_visible_dialog() is None, "Auswahl zu")
    engine.set_sharing, security_ui.other_users, security_ui.verified_state = real, others, state
    window.move_note_to(note, team)
    asked(S1, "Verschieben")
    press("Verschieben")
    until(lambda: place() == (team, "s-team"), "im geteilten Ordner")

    # The shared folder is gone: back out of the trash it is private, and LiNotes says where it lies.
    engine.update(note, trashed=1.0)
    engine.delete(team)
    window.current_note = note
    window.restore_current()
    until(lambda: S2 in visible_texts(window), "Hinweis", 40)          # the ones about moving come first, one after the other
    shot(window, "wiederhergestellt")
    assert place() == (home_id, None) and "trashed" not in engine.get(note)["data"], engine.get(note)
    assert window.current_note == note
    assert not SWALLOWED, SWALLOWED
    print("ALLES OK", flush=True)
    os._exit(0)


main()
