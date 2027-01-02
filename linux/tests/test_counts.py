"""Einzahl und Mehrzahl hinter Zahlen, in allen Sprachen (Karte f5b2cd2e)."""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from linotes import i18n  # noqa: E402

BOARD, CARDS = ("{n} Karte · ", "{n} Karten · "), "Stand {generated} · {n} Karte · {counts}"
FORMS = {                   # (Einzahl, Mehrzahl): {Sprache: Text bei 0, 1, 2}
    ("{n} Notiz", "{n} Notizen"): {"de": ["0 Notizen", "1 Notiz", "2 Notizen"], "en": ["0 notes", "1 note", "2 notes"], "fr": ["0 note", "1 note", "2 notes"]},
    ("{n} Treffer", "{n} Treffer"): {"de": ["0 Treffer", "1 Treffer", "2 Treffer"], "en": ["0 matches", "1 match", "2 matches"], "fr": ["0 résultat", "1 résultat", "2 résultats"]},
    BOARD: {"de": ["0 Karten · ", "1 Karte · ", "2 Karten · "], "en": ["0 cards · ", "1 card · ", "2 cards · "], "fr": ["0 carte · ", "1 carte · ", "2 cartes · "]},
    (CARDS, "Stand {generated} · {n} Karten · {counts}"): {
        "de": ["Stand x · 0 Karten · y", "Stand x · 1 Karte · y", "Stand x · 2 Karten · y"],
        "en": ["As of x · 0 cards · y", "As of x · 1 card · y", "As of x · 2 cards · y"],
        "fr": ["État au x · 0 carte · y", "État au x · 1 carte · y", "État au x · 2 cartes · y"]},
    ("Die Spalte und ihre Karte werden endgültig gelöscht.", "Die Spalte und ihre {n} Karten werden endgültig gelöscht."): {      # eine leere Spalte hat ihren eigenen Text
        "de": [None, "Die Spalte und ihre Karte werden endgültig gelöscht.", "Die Spalte und ihre 2 Karten werden endgültig gelöscht."],
        "en": [None, "The column and its card will be deleted permanently.", "The column and its 2 cards will be deleted permanently."],
        "fr": [None, "La colonne et sa carte seront définitivement supprimées.", "La colonne et ses 2 cartes seront définitivement supprimées."]},
    ("Notizen-Passwort geändert, {n} Notiz neu verschlüsselt.", "Notizen-Passwort geändert, {n} Notizen neu verschlüsselt."): {
        "de": [f"Notizen-Passwort geändert, {n} neu verschlüsselt." for n in ("0 Notizen", "1 Notiz", "2 Notizen")],
        "en": [f"Notes password changed, {n} re-encrypted." for n in ("0 notes", "1 note", "2 notes")],
        "fr": [f"Mot de passe des notes modifié, {n} à nouveau." for n in ("0 note chiffrée", "1 note chiffrée", "2 notes chiffrées")]},
    ("Eine Änderung wurde nicht übertragen", "{n} Änderungen wurden nicht übertragen"): {
        "de": [None, "Eine Änderung wurde nicht übertragen", "2 Änderungen wurden nicht übertragen"],
        "en": [None, "One change couldn’t be synced", "2 changes couldn’t be synced"],
        "fr": [None, "Une modification n’a pas été transférée", "2 modifications n’ont pas été transférées"]},
}
# Hinter der Zahl steht nichts, das sich nach ihr richtet, oder es sind immer mehrere.
FINE = {"{count} offen · {where}", "Die ersten {shown} von {count} Seiten – alle über „Teilen“ in einer anderen App.",
        "… {n} Zeichen ausgelassen …"}          # erst über 2000 Zeichen, davon bleiben 1900: nie weniger als 101 (links.py)


def calls(name):
    for path in sorted((ROOT / "linotes").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == name and node.args and all(isinstance(a, ast.Constant) for a in node.args[:2 if name == "ngettext" else 1]):
                yield path.name, node


def main():
    for (one, many), texts in FORMS.items():
        for language, wanted in texts.items():
            i18n._language, i18n._catalog = language, None
            for n, text in enumerate(wanted):
                if text is not None:
                    assert i18n.ngettext(one, many, n, **({"generated": "x", "counts": "y"} if "counts" in many else {})) == text, (language, n, many)
    used = {(node.args[0].value, node.args[1].value) for _file, node in calls("ngettext")}
    assert set(FORMS) <= used, f"nicht benutzt: {set(FORMS) - used}"
    fixed = [(file, node.args[0].value) for file, node in calls("_")
             if isinstance(node.args[0].value, str) and re.search(r"\{(n|count|total|found)\} [^\W\d_]", node.args[0].value) and node.args[0].value not in FINE]
    assert not fixed, f"Zahl vor festem Wort: {fixed}"
    print("ok – Einzahl und Mehrzahl")


if __name__ == "__main__":
    main()
