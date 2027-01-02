"""Breite Tabellen brechen um und schieben den Fließtext nicht aus dem Fenster (Karte 36566e39).
Echtes Fenster, erfundener Text: python3 tests/test_gui_tabelle.py [--shots DIR]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_gui_abgleich import SWALLOWED, Adw, Gtk, pause, shot, until  # noqa: E402

from linotes import application, model, notes, sync, table  # noqa: E402

LONG = "Die Abnahme der Anlage erfolgt nach der Montage durch eine befähigte Person, das Protokoll kommt zu den Unterlagen."
URL = "https://www.example.org/" + "sehr-lange-adresse-ohne-umbruchstelle/" * 6
WIDE = [["Bezeichnung", "Umfang", "Anforderung", "Nachweis", "Bemerkung"]] + [
    [f"Punkt {n}", LONG, "kurz", LONG[:60], "Donaudampfschifffahrtsgesellschaft"] for n in range(4)]


def main():
    assert table.column_widths([100, 200], [50, 50], 400) == [100, 200]
    assert table.column_widths([100, 1000], [80, 100], 300) == [82, 217]
    assert table.column_widths([500, 500], [170, 170], 300) == [170, 170]

    app = Adw.Application(application_id="io.github.veritasx1.LiNotes.Test")
    app.register(None)
    css = Gtk.CssProvider()
    css.load_from_path(os.path.join(os.path.dirname(application.__file__), "style.css"))
    window = Adw.ApplicationWindow(application=app, default_width=900, default_height=800)
    Gtk.StyleContext.add_provider_for_display(window.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    engine = sync.SyncEngine()
    engine.start_local("Erika")
    pane = notes.NotePane(engine)
    window.set_content(pane)
    blocks = [{"t": "title", "x": "Normen"}, {"t": "body", "x": LONG * 3}, {"t": "body", "x": URL}, model.table_block(WIDE),
              {"t": "body", "x": LONG * 2}, model.table_block([["Tag", "Wer"], ["Mo", "Ben"]])]
    note = engine.put("note", {"body": blocks}, notify=False)
    pane.show_note(note, blocks)
    window.present()
    editor = pane.editor
    tables = [entry["table"] for entry in editor.anchors.values() if entry.get("table")]
    wide, small = sorted(tables, key=lambda t: -len(t.cells))

    def right_edge(widget):
        return widget.compute_bounds(window)[1].get_x() + widget.get_width()

    for width in (900, 560, 420, 1100):
        window.set_default_size(width, 800)
        until(lambda: window.get_width() == width, f"Fenster {width} breit")
        pause(0.8)
        assert right_edge(editor) <= width, (width, right_edge(editor))
        assert right_edge(wide) <= width - 30, (width, right_edge(wide))
        # Every line of the running text ends inside.
        for line in range(editor.buffer.get_line_count()):
            place = editor.buffer.get_iter_at_line(line)[1]
            while True:
                spot = editor.get_iter_location(place)
                assert spot.x <= editor.get_width() - 20, (width, line, spot.x)
                if not editor.forward_display_line(place):
                    break
                if place.get_line() != line:
                    break
        # The whole text of a cell is there: its last character lies inside the cell.
        for row in wide.cells:
            for cell in row:
                end = cell.get_iter_location(cell.get_buffer().get_end_iter())
                assert end.y + end.height <= cell.get_height() and end.x <= cell.get_width(), (width, cell.get_text()[:20], end.y, cell.get_height())
        adjustment = wide.get_hadjustment()
        if width >= 900:
            assert adjustment.get_upper() <= adjustment.get_page_size() + 1, "passt hinein"
        if width == 420:
            assert adjustment.get_upper() > adjustment.get_page_size(), "seitlich rollen"
        assert small.get_width() < 300
        shot(window, f"tabelle-{width}")

    # Content, pasted line breaks and keys.
    assert wide.rows() == WIDE
    cell = small.cells[1][0]
    cell.get_buffer().insert(cell.get_buffer().get_end_iter(), " und\nDi")
    assert small.rows() == [["Tag", "Wer"], ["Mo und Di", "Ben"]]
    assert model.table_rows(editor.to_blocks()[-1]) == small.rows()
    assert editor.edit_source is not None, "Änderung wird gesichert"
    before = cell.get_width()
    cell.get_buffer().insert(cell.get_buffer().get_end_iter(), " und noch viel mehr Text in dieser Zelle")
    until(lambda: cell.get_width() > before, "Spalte wächst mit")
    from gi.repository import Gdk
    small.on_key(None, Gdk.KEY_Tab, 0, Gdk.ModifierType(0), 1, 1)
    assert len(small.cells) == 3, "Tab in der letzten Zelle legt eine Zeile an"
    engine.save_timer.cancel()
    assert not SWALLOWED


if __name__ == "__main__":
    main()
    print("ALLES OK")
