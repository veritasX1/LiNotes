"""Names go into rows, groups, banners and empty pages as plain text: Adw reads their titles as markup, so „Müller & Söhne“ or
„<Entwurf>“ would be missing there (card da69e167). Reads the source, needs no window. Run: python3 tests/test_markup.py"""
import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "linotes"
ROWS = {"ActionRow", "ExpanderRow", "SwitchRow", "ComboRow", "EntryRow", "PasswordEntryRow", "SpinRow", "PreferencesRow", "Banner", "Toast",
        "ButtonRow"}
PAGES = {"PreferencesGroup": ("title", "description"), "StatusPage": ("description",)}


def harmless(node):
    """Fixed words, numbers, or escaped."""
    if isinstance(node, ast.Call):
        name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        return name in ("markup_escape_text", "len", "int", "round", "capitalize", "gb", "format_size") or \
            name in ("_", "ngettext", "pgettext") and all(harmless(k.value) for k in node.keywords)
    if isinstance(node, ast.IfExp):
        return harmless(node.body) and harmless(node.orelse)
    if isinstance(node, ast.BinOp):
        return harmless(node.left) and harmless(node.right)
    if isinstance(node, ast.BoolOp):
        return all(map(harmless, node.values))
    if isinstance(node, ast.JoinedStr):
        return all(harmless(v.value) for v in node.values if isinstance(v, ast.FormattedValue))
    return isinstance(node, ast.Constant)


def open_places(source, name=""):
    out = []
    for call in ast.walk(ast.parse(source)):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)):
            continue
        kind, given = call.func.attr, {k.arg: k.value for k in call.keywords}
        if kind in ROWS and getattr(given.get("use_markup"), "value", True) is not False:
            looked = ("title", "subtitle")
        else:
            looked = PAGES.get(kind, ())
        out += [f"{name}:{call.lineno} {kind} {at}" for at in looked if at in given and not harmless(given[at])]
    return out


class MarkupTest(unittest.TestCase):
    def test_names_are_plain_text(self):
        found = [place for path in sorted(SOURCE.rglob("*.py")) for place in open_places(path.read_text(encoding="utf-8"), str(path.relative_to(SOURCE)))]
        self.assertEqual(found, [], "use_markup=False, or GLib.markup_escape_text for groups and pages")

    def test_it_finds_what_it_looks_for(self):
        self.assertEqual(len(open_places('Adw.ActionRow(title=name)\nAdw.Banner(title=str(e))\nAdw.PreferencesGroup(title=f"{x}")')), 3)
        self.assertEqual(open_places('Adw.ActionRow(use_markup=False, title=name)\nAdw.PreferencesGroup(title=GLib.markup_escape_text(x))\nAdw.Banner(title=_("Fest"))'), [])


if __name__ == "__main__":
    unittest.main()
