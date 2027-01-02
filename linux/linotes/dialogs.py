"""Sign-in page and small dialogs."""

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, GObject, Gtk

from .api import OfflineError
from .i18n import _


ERRORS = {
    "wrong-credentials": _("Anmeldung fehlgeschlagen – der Schlüssel passt nicht zu diesem Account."),
    "too-many-attempts": _("Zu viele Versuche. Bitte warte ein paar Minuten."),
    "invalid-invite": _("Dieser Einladungscode ist ungültig oder wurde schon verwendet."),
    "invalid-username": _("Der Benutzername darf nur aus Kleinbuchstaben, Ziffern, Punkt, Minus und Unterstrich bestehen (2–32 Zeichen)."),
    "username-taken": _("Dieser Benutzername ist schon vergeben."),
    "offline": _("Der Server ist nicht erreichbar. Prüfe die Internetverbindung."),
}


def error_text(error):
    if isinstance(error, OfflineError):
        return ERRORS["offline"]
    return ERRORS.get(getattr(error, "code", ""), _("Fehler: {message}", message=error))


def run_async(function, done):
    """Run a blocking call in a thread and hand the result to the main loop."""
    def worker():
        try:
            result = function()
            GLib.idle_add(lambda: (done(result, None), False)[1])
        except Exception as error:
            # Bind it now: Python deletes "error" when the except block ends (NameError later).
            GLib.idle_add(lambda failure=error: (done(None, failure), False)[1])
    threading.Thread(target=worker, daemon=True).start()


def ask_password(parent, heading, body, callback, hint=None, confirm=False, action="OK", wrong=False, typed=None, problem=None):
    """Ask for a password (optionally twice plus a hint). callback(password, hint).
    Like Apple, the hint shows only after a wrong password (`wrong`), together with that message.
    With `confirm` the window comes back with what was typed, and says what is wrong (f70ba693)."""
    dialog = Adw.AlertDialog(heading=heading, body=body)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    first = Gtk.PasswordEntry(show_peek_icon=True, activates_default=True)
    first.set_property("placeholder-text", _("Passwort"))
    box.append(first)
    second = hint_entry = None
    if confirm:
        second = Gtk.PasswordEntry(show_peek_icon=True, activates_default=True)
        second.set_property("placeholder-text", _("Passwort bestätigen"))
        box.append(second)
        hint_entry = Gtk.Entry(placeholder_text=_("Merkhilfe (empfohlen)"))
        box.append(hint_entry)
        for entry, text in zip((first, second, hint_entry), typed or ()):
            entry.set_text(text)
    if wrong or problem:
        text = problem or _("Falsches Passwort.") + ("\n" + _("Merkhilfe: {hint}", hint=hint) if hint else "")
        label = Gtk.Label(label=text, xalign=0, wrap=True)
        label.add_css_class("error")
        box.append(label)
    dialog.set_extra_child(box)
    dialog.add_response("cancel", _("Abbrechen"))
    dialog.add_response("ok", action)
    dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("ok")
    dialog.set_close_response("cancel")

    def on_response(dialog, response):
        if response != "ok":
            return
        password = first.get_text()
        if confirm:
            if len(password) < 6:
                wrong_with = _("Das Passwort muss mindestens 6 Zeichen haben.")
            elif password != second.get_text():
                wrong_with = _("Die Passwörter stimmen nicht überein.")
            else:
                wrong_with = None
            if wrong_with:
                ask_password(parent, heading, body, callback, confirm=True, action=action,
                             typed=(password, second.get_text(), hint_entry.get_text()), problem=wrong_with)
                return
        callback(password, hint_entry.get_text() if hint_entry else None)

    dialog.connect("response", on_response)
    dialog.present(parent)
    GLib.idle_add(lambda: (first.grab_focus(), False)[1])


def ask_text(parent, heading, callback, text="", placeholder="", action=_("Sichern"), body=None, choices=None, empty=False):
    """Ask for a name. With `choices`, also offer a dropdown; callback(text, choice). [empty]: nothing is an answer, too."""
    dialog = Adw.AlertDialog(heading=heading, body=body or "")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    entry = Gtk.Entry(text=text, placeholder_text=placeholder, activates_default=True)
    box.append(entry)
    dropdown = None
    if choices:
        dropdown = Gtk.DropDown.new_from_strings([label for _key, label in choices])
        box.append(dropdown)
    dialog.set_extra_child(box)
    dialog.add_response("cancel", _("Abbrechen"))
    dialog.add_response("ok", action)
    dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("ok")
    dialog.set_close_response("cancel")

    def on_response(dialog, response):
        value = entry.get_text().strip()
        if response == "ok" and (value or empty):
            choice = choices[dropdown.get_selected()][0] if choices else None
            callback(value, choice)

    dialog.connect("response", on_response)
    dialog.present(parent)
    GLib.idle_add(lambda: (entry.grab_focus(), False)[1])


def invitation(code, server):
    """What „Kopieren“ takes along (22dca474): a message with both, or the other person has no server address."""
    return _("Ich möchte mit dir Notizen und Listen teilen, in der App LiNotes: https://lisoftware.de/linotes/\nBeim ersten Start fragt sie nach zwei Dingen.\nServeradresse: {server}\nEinladungscode: {code}", code=code, server=server)


def loses_text(folder):
    return _("Das hast du einzeln geteilt. Im Ordner „{name}“ sieht es nur, wer auch den Ordner sieht.", name=folder["data"].get("name"))


def loses_inside_text():
    return _("In diesem Ordner hast du schon etwas einzeln geteilt. Wer den Ordner nicht sieht, kann es danach nicht mehr öffnen.")


def confirm(parent, heading, body, action, callback, destructive=True):
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("cancel", _("Abbrechen"))
    dialog.add_response("ok", action)
    dialog.set_response_appearance(
        "ok", Adw.ResponseAppearance.DESTRUCTIVE if destructive else Adw.ResponseAppearance.SUGGESTED,
    )
    dialog.set_close_response("cancel")
    if destructive:
        dialog.set_default_response("cancel")          # Enter never deletes (card bdbca841)
    dialog.connect("response", lambda _dialog, response: response == "ok" and callback())
    dialog.present(parent)
    return dialog
