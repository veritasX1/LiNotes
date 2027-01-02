"""Im dunklen Modus gelten die dunklen Farben, auch wenn er bei laufender App wechselt (Karte 079d2369):
python3 tests/test_gui_dunkel.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Gio, pause, shot, until, widgets  # noqa: E402
from gi.repository import Adw  # noqa: E402
from linotes import application, sync  # noqa: E402

LIGHT, DARK = "#8a5d00", "#ffc940"          # --accent-color in style.css


def main():
    first = sync.SyncEngine()
    first.start_local("Erika Mustermann")
    first.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    until(lambda: window.sidebar.list.get_row_at_index(1) is not None, "Seitenleiste")

    def color():
        rgba = next(widget for widget in widgets(window) if "accent-icon" in widget.get_css_classes()).get_color()
        return "#" + "".join(f"{round(part * 255):02x}" for part in (rgba.red, rgba.green, rgba.blue))
    styles = Adw.StyleManager.get_default()
    for scheme, expected in ((Adw.ColorScheme.FORCE_LIGHT, LIGHT), (Adw.ColorScheme.FORCE_DARK, DARK), (Adw.ColorScheme.FORCE_LIGHT, LIGHT)):
        styles.set_color_scheme(scheme)
        pause(1)
        assert color() == expected, (scheme, color())
        if expected == DARK:
            shot(window, "dunkel")
    if app.sync.save_timer:
        app.sync.save_timer.cancel()
    assert not SWALLOWED, SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")
