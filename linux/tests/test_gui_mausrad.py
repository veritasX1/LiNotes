"""Echte Mausrad-Rasten rollen weich (Karte cec00e2f). Nur in einer eigenen, unsichtbaren GNOME-Sitzung: Der Test bewegt
den Zeiger über Mutter. Ohne LINOTES_TEST_POINTER=1 tut er nichts: python3 tests/test_gui_mausrad.py"""

import faulthandler
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

faulthandler.enable()
if os.environ.get("LINOTES_TEST_POINTER") != "1":
    print("ausgelassen – LINOTES_TEST_POINTER=1 nur in einer eigenen Sitzung setzen")
    sys.exit(0)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from linotes import smoothscroll  # noqa: E402

NAME = "org.gnome.Mutter.RemoteDesktop"
Adw.init()
Gtk.Settings.get_default().set_property("gtk-enable-animations", True)
bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def pause(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False) or time.sleep(0.001)


def call(path, interface, name, arguments=None):
    return bus.call_sync(NAME, path, interface, name, arguments, None, 0, 5000, None)


SESSION = call("/org/gnome/Mutter/RemoteDesktop", NAME, "CreateSession")[0]
call(SESSION, NAME + ".Session", "Start")


def wheel(notches):
    for _ in range(abs(notches)):
        call(SESSION, NAME + ".Session", "NotifyPointerAxisDiscrete", GLib.Variant("(ui)", (0, 1 if notches > 0 else -1)))
        pause(0.08)


def point(dx, dy):
    call(SESSION, NAME + ".Session", "NotifyPointerMotionRelative", GLib.Variant("(dd)", (float(dx), float(dy))))
    pause(0.1)


def watch(adjustment, notches, wait=0.8):
    """What the area does, picture by picture."""
    seen, start = [], adjustment.get_value()
    handler = adjustment.connect("value-changed", lambda a: seen.append(a.get_value()))
    wheel(notches)
    pause(wait)
    adjustment.disconnect(handler)
    values = [start] + seen
    return adjustment.get_value() - start, [b - a for a, b in zip(values, values[1:])]


def text_area(lines):
    view = Gtk.TextView()
    view.get_buffer().set_text("Zeile mit erfundenem Text\n" * lines)
    return smoothscroll.enable(Gtk.ScrolledWindow(child=view, vexpand=True, hexpand=True))


window = Adw.Window(default_width=900, default_height=700)
inner = text_area(60)
inner.set_size_request(-1, 500)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
box.append(inner)
box.append(Gtk.Label(label="\n" * 80))
outer = smoothscroll.enable(Gtk.ScrolledWindow(child=box))
window.set_content(outer)
window.maximize()
window.present()
pause(2)
surface, pointer = window.get_surface(), window.get_display().get_default_seat().get_pointer()
for step in [(100, 100)] * 9 + [(0, -100)] * 9:   # until it is over the upper half (never the top left corner: overview)
    found, x, y, _state = surface.get_device_position(pointer)
    if found and 60 < y < 400:
        break
    point(*step)
assert found and 60 < y < 400, "Zeiger im Fenster"

way, steps = watch(inner.get_vadjustment(), 1)
print("eine Raste:", round(way), [round(s, 1) for s in steps])
assert way > 30, "die Raste kommt an"
assert len(steps) >= 6 and max(steps) < way * 0.6 and steps[0] < way * 0.3, "sie gleitet, statt zu springen"
assert outer.get_vadjustment().get_value() == 0, "nur der innere Bereich"
five, steps = watch(inner.get_vadjustment(), 5)
assert abs(five - 5 * way) < 3 and min(steps) >= -0.01, (five, way)
back, steps = watch(inner.get_vadjustment(), -30, 1.2)
assert inner.get_vadjustment().get_value() == 0 and back < 0, "wieder oben"
# At its end the inner area passes the wheel on.
limit = inner.get_vadjustment().get_upper() - inner.get_vadjustment().get_page_size()
inner.get_vadjustment().set_value(limit)
pause(0.2)
way, steps = watch(outer.get_vadjustment(), 1)
assert way > 30 and len(steps) >= 6, "danach der äußere"
print("ALLES OK")
