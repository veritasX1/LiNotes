"""Nothing stays German in English and French (card 5b6d0df7): every German sentence in the source of both apps is in the
catalogues, and a translation keeps its placeholders.   python3 linux/tests/test_texts.py"""
import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINUX, ANDROID = ROOT / "linux" / "linotes", ROOT / "android" / "app" / "src" / "main" / "java"
CATALOGUES = {language: json.loads((LINUX / "locale" / f"{language}.json").read_text("utf-8")) for language in ("en", "fr")}
GERMAN = re.compile(r"[äöüß]|\b(der|die|das|den|dem|und|nicht|ist|wird|für|mit|von|ein|eine|kein|keine|noch|zum|zur|auf|dein|deine|ohne|bitte)\b", re.I)
STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')
# Not shown to anyone: patterns, SQL, the log („LiNotes: …“).
HIDDEN = re.compile(r"\(\?|^LiNotes: |\b(SELECT|INSERT|UPDATE|CREATE|DELETE|ALTER) ")
CALLS = re.compile(r"\b(Log\.\w|log\.\w+|print|listLog)\(|android\.util\.Log")


def unescape(found):
    code = found[1]
    return chr(int(code[1:], 16)) if len(code) == 5 else {"n": "\n", "t": "\t"}.get(code, code)


def shown(text):
    return " " in text and re.match(r"[„A-ZÄÖÜ(]", text) and GERMAN.search(text) and not HIDDEN.search(text)


def sentences():
    """(file, line, text) of each German text: two words or more, beginning like a sentence."""
    for path in sorted(LINUX.rglob("*.py")):
        tree = ast.parse(path.read_text("utf-8"))
        notes = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}      # docstrings
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in notes and shown(node.value.strip()):
                yield path.name, node.lineno, node.value.strip()
    for path in sorted(ANDROID.rglob("*.kt")):
        source = re.sub(r"/\*[\s\S]*?\*/", lambda m: "\n" * m[0].count("\n"), path.read_text("utf-8"))
        for number, line in enumerate(source.split("\n"), 1):
            for found in STRING.finditer(line):
                before = STRING.sub("", line[:found.start()])
                if "//" in before:
                    break
                text = re.sub(r"\\(u[0-9A-Fa-f]{4}|.)", unescape, found[1]).strip()
                if shown(text) and not CALLS.search(before):
                    yield path.name, number, text


class Texts(unittest.TestCase):
    def test_every_german_sentence_has_a_translation(self):
        for language, texts in CATALOGUES.items():
            forms = "\n".join([*texts, *KEPT])
            self.assertEqual([], [s for s in sentences() if s[2] not in forms], language)

    def test_no_sentence_is_put_together_from_pieces(self):
        """„In “ + „In Settings …“: each piece was translated by itself (card 220208cf). A text is one entry."""
        said = r'\b(?:tr|_)\("(?:[^"\\]|\\.)*"(?:,[^()]*)?\)'
        pieces = re.compile(said + r'\s*\+\s*(?:"(?:\s|\\n)*"\s*\+\s*)?(?:tr|_)\("')      # also with a space or a line break put between them
        for made in ('tr("Eins.") + tr("Zwei.")', 'tr("Eins.") + " " +\n    tr("Zwei.")', '_("Eins {n}.", n=1) + " " + _("Zwei.")', 'tr("Eins.") + "\\n" + tr("Zwei.")'):
            self.assertTrue(pieces.search(made), made)
        sources = sorted(ANDROID.rglob("*.kt")) + sorted((Path(__file__).resolve().parents[1] / "linotes").glob("*.py"))
        found = [(path.name, path.read_text("utf-8")[:m.start()].count("\n") + 1) for path in sources for m in pieces.finditer(path.read_text("utf-8"))]
        self.assertEqual([], found)
        for language, texts in CATALOGUES.items():
            twice = [t for t in texts.values() if isinstance(t, str) and re.search(r"\b(in|the|dans les|les) \1\b", t, re.I)]
            self.assertEqual([], twice, language)

    def test_the_help_says_when_notes_lock_again(self):
        """Card 220208cf: the help said 10 minutes, both programs lock after 5."""
        linux = Path(__file__).resolve().parents[1] / "linotes"
        minutes = {re.search(r"AUTO_LOCK_SECONDS = (\d+) \* 60\b", (linux / "window.py").read_text("utf-8"))[1],
                   re.search(r"vaultUsed > (\d+) \* 60 \* 1000", (ANDROID / "io/github/veritasx1/linotes/ui/AppState.kt").read_text("utf-8"))[1]}
        self.assertEqual(1, len(minutes))
        n = minutes.pop()
        for path in (linux / "security_ui.py", ANDROID / "io/github/veritasx1/linotes/ui/SecurityScreens.kt"):
            self.assertIn(f"nach {n} Minuten ohne Benutzung", path.read_text("utf-8"), path.name)
        for language, word in (("en", "minutes without use"), ("fr", "minutes sans utilisation")):
            said = [t for german, t in CATALOGUES[language].items() if "Minuten ohne Benutzung" in german]
            self.assertEqual(2, len(said))
            for text in said:
                self.assertIn(f"{n} {word}", text)

    def test_translations_keep_their_placeholders(self):
        names = lambda text: set(re.findall(r"(?<!\\text)\{(\w+)\}", text))      # noqa: E731
        for language, texts in CATALOGUES.items():
            for german, translated in texts.items():
                for form in translated.values() if isinstance(translated, dict) else [translated]:
                    missing = names(german) - names(form)
                    self.assertTrue(not missing or isinstance(translated, dict) and missing == {"n"}, (language, german, form))


    def test_the_shortcut_locks_what_is_open(self):
        """Card d2910cb1: Strg+Alt+L locks the unlocked notes again – the app, the help and the translations say so."""
        root = Path(__file__).resolve().parents[2]
        for path, said in (("linux/linotes/shortcuts.py", "Entsperrte Notizen wieder sperren"), ("homepage/hilfe.html", "entsperrte Notizen wieder sperren"),
                           ("homepage/en/hilfe.html", "lock unlocked notes again"), ("homepage/fr/hilfe.html", "reverrouiller les notes déverrouillées")):
            self.assertIn(said, (root / path).read_text(encoding="utf-8"), path)
        self.assertEqual([CATALOGUES[language]["Entsperrte Notizen wieder sperren"] for language in ("en", "fr")],
                         ["Lock unlocked notes again", "Reverrouiller les notes déverrouillées"])


# German on purpose: nothing so far.
KEPT = ()

if __name__ == "__main__":
    unittest.main()
