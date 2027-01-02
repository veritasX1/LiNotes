import json
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import recording
from .sync import SyncEngine
from .window import LiNotesWindow
from .i18n import _

APP_ID = "io.github.veritasx1.LiNotes"


class LiNotesApplication(Adw.Application):

    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.sync = None
        self.start_with_new_note = self.start_with_today = False
        # Quick note from anywhere: "linotes --neue-notiz" (dock menu, own keyboard shortcut).
        self.add_main_option("neue-notiz", ord("n"), GLib.OptionFlags.NONE, GLib.OptionArg.NONE, _("Neue Notiz anlegen"), None)
        self.add_main_option("heute", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE, _("Tagesnotiz"), None)

    def do_handle_local_options(self, options):
        if options.contains("neue-notiz"):
            self.register(None)
            if self.get_is_remote():
                # LiNotes is already running: open the new note there.
                self.activate_action("new-note", None)
                return 0
            self.start_with_new_note = True
        if options.contains("heute"):
            self.register(None)
            if self.get_is_remote():
                self.activate_action("today", None)
                return 0
            self.start_with_today = True
        return -1

    def do_startup(self):
        Adw.Application.do_startup(self)
        GLib.set_application_name("LiNotes")
        display = Gdk.Display.get_default()
        data = Path(__file__).resolve().parent.parent / "data"
        Gtk.IconTheme.get_for_display(display).add_search_path(str(data))
        Gtk.Window.set_default_icon_name(APP_ID)
        css = Gtk.CssProvider()
        css.load_from_path(str(Path(__file__).with_name("style.css")))
        # GTK does not tell a provider of our own about light and dark: "@media (prefers-color-scheme: dark)" never applied (079d2369).
        if css.find_property("prefers-color-scheme"):
            styles = Adw.StyleManager.get_default()
            follow = lambda *_: css.set_property("prefers-color-scheme", Gtk.InterfaceColorScheme.DARK if styles.get_dark() else Gtk.InterfaceColorScheme.LIGHT)          # noqa: E731
            styles.connect("notify::dark", follow)
            follow()
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        for name, callback in (("quit", self.quit_app), ("about", self.about), ("new-note", self.new_note), ("today", self.open_today)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, function=callback: function())
            self.add_action(action)
        # Clicking a notification (e.g. an @-mention) opens the note.
        open_note = Gio.SimpleAction.new("open-note", GLib.VariantType.new("s"))
        open_note.connect("activate", lambda _a, note_id: self.open_note(note_id.get_string()))
        self.add_action(open_note)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("win.lock-all", ["<Control><Alt>l"])
        self.set_accels_for_action("win.print-note", ["<Control>p"])
        self.set_accels_for_action("win.export-note", ["<Control><Shift>e"])
        self.set_accels_for_action("win.shortcuts", ["F1"])

    def do_activate(self):
        if self.sync is None:
            self.sync = SyncEngine()
            recording.clean_up()
            self.sync.files.forget_shown()
        window = self.get_active_window() or LiNotesWindow(self, self.sync)
        window.present()
        if self.start_with_new_note:
            self.start_with_new_note = False
            GLib.idle_add(lambda: (self.new_note(), False)[1])
        if self.start_with_today:
            self.start_with_today = False
            GLib.idle_add(lambda: (self.open_today(), False)[1])

    def open_note(self, note_id):
        if self.sync is None:
            self.activate()
        window = self.get_active_window() or LiNotesWindow(self, self.sync)
        if isinstance(window, LiNotesWindow) is False:
            window = next((w for w in self.get_windows() if isinstance(w, LiNotesWindow)), window)
        window.present()
        if window.pages.get_visible_child_name() == "main":
            window.open_linked_note(note_id)

    def new_note(self):
        if self.sync is None:
            self.activate()
            return
        window = self.get_active_window() or LiNotesWindow(self, self.sync)
        window.present()
        if window.pages.get_visible_child_name() == "main":
            window.new_note()

    def open_today(self):
        if self.sync is None:
            self.activate()
        window = next((w for w in self.get_windows() if isinstance(w, LiNotesWindow)), None) or LiNotesWindow(self, self.sync)
        window.present()
        if window.pages.get_visible_child_name() == "main":
            window.open_today()

    def quit_app(self):
        for window in self.get_windows():
            window.close()

    def do_shutdown(self):
        if self.sync is not None:
            for window in self.get_windows():
                if hasattr(window, "note_pane"):
                    window.note_pane.editor.flush()
            self.sync.save_or_tell()
            self.sync.send_last()
            self.sync.files.forget_shown()
        Adw.Application.do_shutdown(self)

    def about(self):
        dialog = Adw.AboutDialog(
            application_name="LiNotes", application_icon=APP_ID, version="2.4",
            developer_name="LiSoftware",
            comments=_("Notizen, Listen, Aufgaben und Pläne – auf deinem eigenen Server.\nEntwickelt in Schleswig-Holstein."),
            copyright="© 2026 LiSoftware", license_type=Gtk.License.GPL_3_0,
            website="https://lisoftware.de/linotes/", issue_url="https://github.com/veritasX1/LiNotes/issues",
        )
        # Rechtliches (card 5f4aee29, wie LiMail): was LiNotes mitliefert und unter Ubuntu nutzt – aus shared/lizenzen
        data = load_licenses()
        if data:
            texts = data["texts"]
            for lib in data["ubuntu"]:
                if lib["text"] and texts.get(lib["text"], "").strip():
                    dialog.add_legal_section(lib["name"], " · ".join(part for part in (lib["version"], lib["license"]) if part), Gtk.License.CUSTOM, GLib.markup_escape_text(texts[lib["text"]]))
                else:
                    dialog.add_legal_section(lib["name"], " · ".join(part for part in (lib["version"], lib["license"]) if part), Gtk.License.UNKNOWN, None)
        dialog.present(self.get_active_window())


def load_licenses():
    """shared/lizenzen/lizenzen.json (tools/lizenzen.py), next to the code when installed."""
    here = Path(__file__).resolve().parent
    for path in (here.parents[1] / "shared" / "lizenzen" / "lizenzen.json", here / "lizenzen.json"):
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return None


def main():
    return LiNotesApplication().run(sys.argv)
