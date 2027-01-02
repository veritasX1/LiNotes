"""Hinweise unten im Fenster zeigen jeden Namen und sind bis zum Ende zu lesen (Karte da69e167). Echtes Fenster, erfundene Daten, kein
Server: python3 tests/test_gui_hinweise.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, Gtk, pause, shot, widgets  # noqa: E402
from linotes import application, sync  # noqa: E402

NAME = "Müller & Söhne <Entwurf>"


def problem(window, text):
    """None, wenn [text] ganz zu lesen ist, sonst was fehlt."""
    pause(1)          # der Hinweis fährt erst herein
    label = next((w for w in widgets(window.toasts) if isinstance(w, Gtk.Label) and w.get_mapped() and w.get_text() == text), None)
    if label is None:
        return "fehlt"
    layout, (_ok, box) = label.get_layout(), label.compute_bounds(window.toasts)
    whole = (not layout.is_ellipsized() and layout.get_pixel_size()[1] <= label.get_height() + 1 and box.get_x() >= 0
             and box.get_x() + box.get_width() <= window.get_width() and box.get_y() + box.get_height() <= window.toasts.get_height())
    return None if whole else "abgeschnitten"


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
    found = []

    def look(tell, text, name):
        tell()
        what = problem(window, text)
        shot(window, name)
        if what:
            found.append((what, text))
        window.toasts.dismiss_all()
        pause(0.6)

    window.sync.kept_copies.append(NAME)
    look(window.tell_copies, f"Gleichzeitig geändert – deine Fassung liegt zusätzlich als „{NAME}“ daneben.", "hinweis-gleichzeitig")
    window.sync.rescued.append(NAME)
    look(window.tell_copies, f"Kein Zugriff mehr – deine Fassung liegt als „{NAME}“ in deinen Notizen.", "hinweis-gerettet")
    Gtk.Settings.get_default().set_property("gtk-xft-dpi", int(96 * 1024 * 1.5))
    window.set_default_size(700, 600)          # narrower, the whole window is cut off, not only the hint
    pause(0.6)
    long = "Gleichzeitig geändert – deine Fassung liegt zusätzlich als „" + "Einkaufsliste für den Ausflug ans Meer" + "“ daneben."
    look(lambda: window.toast(long, 0), long, "hinweis-schmal")
    assert not found, found
    assert not SWALLOWED, SWALLOWED
    print("ALLES OK", flush=True)
    os._exit(0)


main()
