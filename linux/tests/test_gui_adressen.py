"""Adressen aus einer Notiz: die üblichen öffnen sich gleich, andere erst nach Rückfrage. Echtes Fenster, erfundene Notiz, geöffnet wird
nichts: python3 tests/test_gui_adressen.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Adw, Gio, Gtk, pause, shot, until, widgets  # noqa: E402
from linotes import application, links, sync  # noqa: E402

OPENED = []
links.launch = lambda url, window: OPENED.append(url)

USUAL = ["https://example.org/a?b=c#d", "HTTP://example.org", "mailto:erika@example.org", "tel:+49301234", "limail://x", "lical://x", "linotes://x"]
OTHERS = ["file:///etc/hosts", "FILE:///etc/hosts", "smb://example.org/x", "javascript:alert(1)", "example.org", "//example.org/x", "/etc/hosts", "httpsx://a", "https", "x-https://a",
          "https//a", "ftp://a"]


def test_kinds():
    for url in USUAL:
        assert links.is_usual(links.address(url)), url
    for url in OTHERS:
        assert not links.is_usual(links.address(url)), url
    for raw, clean in {"  https://a.de ": "https://a.de", "\n\tfile:///x": "file:///x", "fi\nle:///x": "file:///x", "ht\0tps://a": "https://a", "\u202efile:///x": "file:///x",
                       "\u200bfile:///x": "file:///x", "WWW.a.de": "https://WWW.a.de", "www.a.de": "https://www.a.de", None: "", 7: "", "  ": "", "\x01": ""}.items():
        assert links.address(raw) == clean, (raw, links.address(raw))


def test_very_long():
    short, long = "file:///" + "a" * 1992, "file:///" + "b" * 5000 + "/ende"
    assert links.in_view(short) == short
    shown = links.in_view(long)
    assert shown.startswith(long[:1500]) and shown.endswith(long[-400:]) and f"… {len(long) - 1900} Zeichen ausgelassen …" in shown and len(shown) < 1950


def main():
    test_kinds()
    test_very_long()
    engine = sync.SyncEngine()
    engine.start_local("Erika Mustermann")
    wrong = "file:///tmp/" + "sehr-langer-ordner/" * 30 + "ende.txt"
    blocks = [{"t": "title", "x": "Adressen"}] + [{"t": "link", "u": url, "x": url, "n": "Fotos vom Ausflug", "dm": "example.org"} for url in ("https://example.org", wrong)]
    note = engine.put("note", {"body": blocks, "modified": 1767200000}, notify=False)
    engine.save()
    app = application.LiNotesApplication()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    window = app.get_active_window()
    pause(1)
    window.open_note(note["id"])
    pause(1)
    cards = {}
    for widget in widgets(window):
        if "link-card" in widget.get_css_classes() or "file-card" in widget.get_css_classes():
            cards[len(cards)] = widget
    assert len(cards) == 2, cards

    def click(card):
        for controller in card.observe_controllers():
            if isinstance(controller, Gtk.GestureClick) and controller.get_button() != 3:
                controller.emit("released", 1, 5.0, 5.0)
        pause(0.4)
    asked = lambda: window.get_visible_dialog()
    click(cards[0])
    assert OPENED == ["https://example.org"] and asked() is None, OPENED
    click(cards[1])
    dialog = asked()
    assert isinstance(dialog, Adw.AlertDialog) and OPENED == ["https://example.org"], OPENED
    assert dialog.get_default_response() == dialog.get_close_response() == "cancel"
    assert any(isinstance(w, Gtk.Label) and w.get_label() == wrong for w in widgets(dialog)), "die ganze Adresse"
    shot(window, "adresse-fragen")
    dialog.close()
    until(lambda: asked() is None, "Rückfrage zu")
    assert OPENED == ["https://example.org"], "Abbrechen öffnet nichts"
    click(cards[1])
    asked().emit("response", "open")
    assert OPENED == ["https://example.org", wrong], OPENED
    asked().force_close()
    pause(0.3)
    assert not SWALLOWED, SWALLOWED
    print("ALLES OK", flush=True)
    os._exit(0)


main()
