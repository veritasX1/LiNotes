"""Kennt der Server den Account nicht, sagt das Hauptfenster es einmal als Fenster, danach als Zeile, und „Abmelden“ warnt richtig.
Echtes Fenster, erfundene Daten, kein Server: python3 tests/test_gui_unbekannt.py [--shots DIR]"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, pause, shot  # noqa: E402
from linotes import application, sync  # noqa: E402


def main():
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    engine.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    pause(1)
    sync.SyncEngine.is_local = property(lambda _self: False)
    assert not window.stranger_banner.get_revealed()

    def shown():
        dialog = window.get_visible_dialog()
        return dialog.get_heading() if dialog else None

    window.sync.set_stranger(True)
    pause(1)
    assert window.stranger_banner.get_revealed() and "Der Server kennt deinen Account nicht." in window.stranger_banner.get_title()
    assert shown() == "Der Server kennt deinen Account nicht" and "nichts gelöscht" in window.get_visible_dialog().get_body()
    shot(window, "unbekannt-fenster")
    window.get_visible_dialog().close()
    pause(0.6)
    window.sync.set_stranger(True)
    pause(0.6)
    assert shown() is None and window.stranger_banner.get_revealed()
    shot(window, "unbekannt-zeile")
    # Der Knopf öffnet es wieder, „Erneut versuchen“ fragt gleich nach.
    window.stranger_banner.emit("button-clicked")
    pause(0.6)
    asked = []
    window.sync.ask_again = lambda: asked.append(1) and False
    assert window.get_visible_dialog().get_response_enabled("again")
    window.get_visible_dialog().emit("response", "again")
    window.get_visible_dialog().force_close()
    pause(0.6)
    assert asked == [1] and shown() is None
    # Gleich danach bleibt der Knopf zwei Minuten grau: Zehn falsche Anmeldungen sperren alle hinter dieser Adresse.
    window.sync.tapped_at = time.monotonic()
    window.stranger_banner.emit("button-clicked")
    pause(0.6)
    assert not window.get_visible_dialog().get_response_enabled("again")
    window.get_visible_dialog().close()
    pause(0.6)
    window.sign_out()
    pause(0.6)
    assert shown() == "Abmelden und Notizen löschen?" and "sonst nirgends mehr" in window.get_visible_dialog().get_body()
    shot(window, "unbekannt-abmelden")
    window.get_visible_dialog().close()
    window.sync.set_stranger(False)
    pause(1)
    assert not window.stranger_banner.get_revealed() and window.sync.user
    window.sync.older_backup = True
    window.show_stranger()
    pause(0.6)
    assert shown() == "Auf dem Server liegt ein älterer Stand"
    shot(window, "aeltere-sicherung")
    window.get_visible_dialog().close()
    pause(0.6)
    window.show_stranger()
    assert shown() is None
    assert not SWALLOWED, SWALLOWED
    print("ALLES OK", flush=True)
    os._exit(0)


main()
