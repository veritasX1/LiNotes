"""Ein deutsches Wort, zwei Bedeutungen: Einzahl und Mehrzahl sind getrennt übersetzt (Karte 8bcc397e)."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))
from linotes import i18n  # noqa: E402

WORDS = {"Ordner": ("Folder", "Folders", "Dossier", "Dossiers"), "Gesperrt": ("Locked", "Locked", "Verrouillée", "Verrouillées"),
         "Geteilt": ("Shared", "Shared", "Partagé", "Partagés")}


def main():
    for place, language in enumerate(("en", "fr")):
        i18n._language, i18n._catalog = language, None
        for word, texts in WORDS.items():
            assert (i18n.ngettext(word, word, 1), i18n._(word)) == texts[2 * place:2 * place + 2], (language, word)
        assert i18n._("März") == ("March", "mars")[place]
        assert i18n._("Geändert von") == ("Changed by", "Modifié par")[place]
    i18n._language, i18n._catalog = "de", None
    assert all(i18n.ngettext(word, word, 1) == i18n._(word) == word for word in WORDS)
    # A folder, a note, a shared thing: where one is meant, both apps say so.
    linux = "".join(path.read_text(encoding="utf-8") for path in (ROOT / "linux" / "linotes").glob("*.py"))
    android = "".join(path.read_text(encoding="utf-8") for path in (ROOT / "android/app/src/main").rglob("*.kt"))
    assert not re.search(r'"name", (tr|_)\("Ordner"\)|"folder"(: _| to tr)\("Ordner"\)|(:|else) (tr|_)\("Ordner"\)|get\("name", "Ordner"\)', linux + android)
    print("ok – Einzahl und Mehrzahl")


if __name__ == "__main__":
    main()
