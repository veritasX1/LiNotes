"""The French texts say „vous“ throughout (card b14de1e4): python3 linux/tests/test_french.py"""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1] / "linotes" / "locale" / "fr.json"
INFORMAL = re.compile(r"\b(?i:tu|ton|ta|tes|toi|te)\b|(?:^|[.!?:] |\")(?:Choisis|Vérifie|Tape|Ajoute|Ouvre|Écris|Saisis|Mets|Essaie|Clique|Appuie|Glisse|Ferme|Envoie|Supprime)\b")


class French(unittest.TestCase):
    def test_says_vous(self):
        texts = {k: t for k, t in json.loads(CATALOGUE.read_text("utf-8")).items() if not k.startswith("Ich möchte mit dir")}      # one friend to another
        self.assertEqual([], [json.dumps(t, ensure_ascii=False) for t in texts.values() if INFORMAL.search(json.dumps(t, ensure_ascii=False))])

    def test_shared_folders_are_named_in_every_language(self):
        """Card 52c6836f: „(geteilt)“ stayed German. Each language in its own run, the texts are read once at the start."""
        for language, shared in (("de", "Reise (geteilt)"), ("en", "Reise (shared)"), ("fr", "Reise (partagé)")):
            code = ("from linotes import model; f = {'id': 'o1', 'kind': 'folder', 'share': 's1', 'data': {'name': 'Reise'}}; "
                    "print(model.folder_label(None, f)); print(model.folder_label(None, {**f, 'share': None}))")
            out = subprocess.run([sys.executable, "-c", code], cwd=CATALOGUE.parents[2], env={**os.environ, "LINOTES_LANGUAGE": language},
                                 capture_output=True, text=True, check=True).stdout
            self.assertEqual([shared, "Reise"], out.splitlines())


if __name__ == "__main__":
    unittest.main()
