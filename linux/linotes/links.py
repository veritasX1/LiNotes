"""Opening an address from a note: the usual kinds at once, any other only after asking, with the whole address in view. A card shows
the title whoever made it has chosen. The same kinds are in Android."""

import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango  # noqa: E402

from .i18n import _  # noqa: E402

USUAL = ("http", "https", "mailto", "tel", "limail", "lical", "linotes")


def address(text):
    """What is opened, and shown before: without signs nobody sees."""
    text = "".join(sign for sign in text if sign.isprintable()).strip() if isinstance(text, str) else ""
    return "https://" + text if text.lower().startswith("www.") else text


def in_view(url):
    """Of a very long one the beginning and the end, and that something is missing between them. As in Android."""
    if len(url) <= 2000:
        return url
    return url[:1500] + "\n\n" + _("… {n} Zeichen ausgelassen …", n=len(url) - 1900) + "\n\n" + url[-400:]


def is_usual(url):
    kind = re.match(r"([A-Za-z][A-Za-z0-9+.-]*):", url)
    return bool(kind) and kind[1].lower() in USUAL


def launch(url, window):
    Gtk.UriLauncher.new(url).launch(window, None, None)


def open_link(widget, text):
    url = address(text)
    if not url:
        return
    window = widget.get_root()
    if is_usual(url):
        launch(url, window)
        return
    dialog = Adw.AlertDialog(heading=_("Diese Adresse öffnen?"),
                             body=_("Das ist keine gewöhnliche Webadresse. Sie kann eine Datei oder ein anderes Programm öffnen."))
    as_it_is = Pango.AttrList()
    as_it_is.insert(Pango.attr_insert_hyphens_new(False))          # none that is not in the address
    whole = Gtk.Label(label=in_view(url), attributes=as_it_is, wrap=True, wrap_mode=Pango.WrapMode.CHAR, selectable=True, can_focus=False, xalign=0)
    dialog.set_extra_child(Gtk.ScrolledWindow(child=whole, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=200))
    dialog.add_response("cancel", _("Abbrechen"))
    dialog.add_response("open", _("Öffnen"))
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")
    dialog.connect("response", lambda _dialog, response: launch(url, window) if response == "open" else None)
    dialog.present(window)
