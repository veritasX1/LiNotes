"""Eine volle Platte steht auch im eigenen Notizfenster, nicht nur im Hauptfenster (Karte d3346941). Echtes Fenster, erfundene Daten,
kein Server: python3 tests/test_gui_voll.py [--shots DIR]"""

import os
import sys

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
    note = window.sync.put("note", {"created": 1.0, "modified": 1.0,
                                    "body": [{"t": "body", "x": "Wanderkarte"}]})
    window.open_note_window(note["id"])
    pause(1)
    own = next(iter(window.note_windows))
    assert not own.unsaved_banner.get_revealed()
    window.sync.set_unsaved(True)
    pause(1)
    assert own.unsaved_banner.get_revealed() and "Der Speicher ist voll." in own.unsaved_banner.get_title()
    shot(own, "voll-notizfenster")
    # Ein Fenster, das erst jetzt aufgeht, weiß es auch.
    own.close()
    pause(0.6)
    assert own.show_unsaved not in window.sync.unsaved_listeners
    window.open_note_window(note["id"])
    pause(1)
    own = next(iter(window.note_windows))
    assert own.unsaved_banner.get_revealed()
    window.sync.set_unsaved(False)
    pause(1)
    assert not own.unsaved_banner.get_revealed()
    assert not SWALLOWED, SWALLOWED
    print("ALLES OK", flush=True)
    os._exit(0)


main()
