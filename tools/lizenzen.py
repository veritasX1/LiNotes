#!/usr/bin/env python3
"""Rechtshinweis (card 5f4aee29; wie LiMail 91b79ccc): baut shared/lizenzen/lizenzen.json –
LiNotes selbst, was es mitliefert (QR-Code-Bibliothek) und was es unter Ubuntu vom System nutzt, jeweils mit Lizenz.
Ubuntu zeigt es im Info-Dialog unter „Rechtliches“.

    python3 tools/lizenzen.py

Die Texte kommen aus der mitgelieferten Datei selbst (Kopf von qrcodegen.py) und aus
/usr/share/common-licenses (GPL-3). Neue Bibliothek: unten eintragen, Skript laufen lassen, Datei committen."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "shared" / "lizenzen" / "lizenzen.json"
LINOTES = ROOT / "linux" / "linotes"

# Name, Version, Lizenz (SPDX), Text-Schlüssel ("" = kein Text, Systempaket), Verwendung
SHIPPED = [
    ("QR Code generator library (Project Nayuki)", "777682a (04.01.2025, nach 1.8.0)", "MIT", "qrcodegen", "QR-Codes zum Teilen und Anmelden (mitgeliefert)"),
]
# Android (card e33723b6): what the app ships, shown under Einstellungen › Lizenzen. Which libraries those are says
# tools/lizenzen/android.txt (card e54876f5), the list of the release build; LicensesTest compares it with the build.
# Name, starts of the libraries in that list (none: a part of another one), licence, text, use
ANDROID = [
    ("Android Jetpack (androidx.*, Compose)", ["androidx."], "Apache-2.0", "Apache-2.0", "Oberfläche"),
    ("Kotlin", ["org.jetbrains.kotlin:"], "Apache-2.0", "Apache-2.0", "Programmiersprache"),
    ("kotlinx.coroutines", ["org.jetbrains.kotlinx:kotlinx-coroutines-"], "Apache-2.0", "Apache-2.0", "Arbeit im Hintergrund"),
    ("kotlinx.atomicfu", ["org.jetbrains.kotlinx:atomicfu"], "Apache-2.0", "Apache-2.0", "von CameraX genutzt"),
    ("CameraX", ["androidx.camera:camera-"], "Apache-2.0", "Apache-2.0", "Kamera für QR-Codes"),
    ("libyuv", [], "BSD-3-Clause", "libyuv", "Bildumwandlung, Teil von CameraX"),
    ("Media3", ["androidx.media3:"], "Apache-2.0", "Apache-2.0", "von CameraX genutzt"),
    ("ZXing core", ["com.google.zxing:"], "Apache-2.0", "Apache-2.0", "QR-Codes zeichnen und lesen"),
    ("Guava", ["com.google.guava:guava:", "com.google.guava:failureaccess:", "com.google.guava:listenablefuture:"], "Apache-2.0", "Apache-2.0", "von CameraX genutzt"),
    ("Dagger", ["com.google.dagger:"], "Apache-2.0", "Apache-2.0", "von CameraX genutzt"),
    ("Checker Framework", ["org.checkerframework:"], "MIT", "checker", "Anmerkungen im Code von Guava"),
    ("JSpecify", ["org.jspecify:"], "Apache-2.0", "Apache-2.0", "Anmerkungen im Code"),
    ("JSR 305", ["com.google.code.findbugs:jsr305:"], "Apache-2.0", "Apache-2.0", "Anmerkungen im Code"),
    ("Error Prone", ["com.google.errorprone:"], "Apache-2.0", "Apache-2.0", "Anmerkungen im Code"),
    ("J2ObjC", ["com.google.j2objc:"], "Apache-2.0", "Apache-2.0", "Anmerkungen im Code"),
    ("AutoValue", ["com.google.auto.value:"], "Apache-2.0", "Apache-2.0", "Anmerkungen im Code"),
    ("JetBrains Annotations", ["org.jetbrains:annotations:"], "Apache-2.0", "Apache-2.0", "Anmerkungen im Code"),
    ("javax.inject", ["javax.inject:"], "Apache-2.0", "Apache-2.0", "von Dagger genutzt"),
    ("jakarta.inject", ["jakarta.inject:"], "Apache-2.0", "Apache-2.0", "von Dagger genutzt"),
]
LIBYUV = """Copyright 2011 The LibYuv Project Authors. All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

* Neither the name of Google nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""
UBUNTU = [
    ("GTK 4, libadwaita, GLib, Pango, GdkPixbuf", "Ubuntu", "LGPL-2.1-or-later", "", "Oberfläche (Ubuntu-Pakete, nicht mitgeliefert)"),
    ("Graphene", "Ubuntu", "MIT", "", "Grafik der Oberfläche (Ubuntu-Paket)"),
    ("GStreamer", "Ubuntu", "LGPL-2.1-or-later", "", "Sprachnotizen (Ubuntu-Paket)"),
    ("libsecret", "Ubuntu", "LGPL-2.1-or-later", "", "Schlüsselbund (Ubuntu-Paket)"),
    ("PyGObject", "Ubuntu", "LGPL-2.1-or-later", "", "Python-Anbindung (Ubuntu-Paket)"),
    ("pycairo", "Ubuntu", "LGPL-2.1-only / MPL-1.1", "", "Zeichnen und PDF (Ubuntu-Paket)"),
    ("python3-cryptography", "Ubuntu", "Apache-2.0 / BSD", "", "Ende-zu-Ende-Verschlüsselung (Ubuntu-Paket)"),
    ("Python 3", "Ubuntu", "PSF-2.0", "", "Programmiersprache (Ubuntu-Paket)"),
    ("poppler-utils", "Ubuntu", "GPL-2.0-or-later", "", "PDF-Vorschau (als Programm aufgerufen)"),
]


def reflow(text):
    """Calm paragraphs like iOS „Rechtliches“ (486dbb6a): hard line breaks inside a paragraph
    become spaces, indentation goes, separator lines (----) are dropped; headings (ALL CAPS or centred) and list
    items start their own line, the lines below an item join it."""
    out, para = [], []
    def flush():
        if para:
            out.append(" ".join(para))
            para.clear()
    def blank():
        flush()
        if out and out[-1]:
            out.append("")
    for line in text.splitlines():
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        letters = [c for c in stripped if c.isalpha()]
        if not stripped:
            blank()
        elif re.match(r"^#{1,6}\s", stripped):
            blank(); out.append(stripped.lstrip("#").strip()); out.append("")   # Markdown heading, without the #
        elif len(stripped) >= 3 and not set(stripped) - set("-=_*~ "):
            blank()                                   # ---------- separator
        elif (letters and all(c.isupper() for c in letters) and len(stripped) <= 80) or (indent >= 8 and len(stripped) <= 60 and not para):
            blank(); out.append(stripped); out.append("")   # heading
        elif re.match(r"^([-*•]|\(?[0-9]{1,2}[.)]|\([a-z]{1,3}\))\s", stripped):
            flush(); para.append(stripped)            # list item: own line, following lines join it
        else:
            para.append(stripped)
    flush()
    while out and not out[-1]:
        out.pop()
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def qrcodegen_text():
    """The MIT notice from the head of qrcodegen.py, without the comment marks."""
    lines = []
    for line in (LINOTES / "qrcodegen.py").read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            break
        lines.append(line[1:].strip())
    return "\n".join(lines).strip()


def shipped_android():
    """The Android entries with the versions of the build, and the list itself. A library without an entry, or an entry without
    its library, ends this: nothing may be missing silently."""
    listed = (ROOT / "tools" / "lizenzen" / "android.txt").read_text(encoding="utf-8").split()
    starts = [(start, name) for name, all_, *_ in ANDROID for start in all_]
    of = {}
    for line in listed:
        fitting = max((s for s in starts if line.startswith(s[0])), key=lambda s: len(s[0]), default=None)
        if not fitting:
            raise SystemExit(f"Keine Lizenz eingetragen: {line}")
        of.setdefault(fitting[1], []).append(line)
    bom = re.search(r"compose-bom:([0-9.]+)", (ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")).group(1)
    entries = []
    for name, starts_, license_, text, use in ANDROID:
        if starts_ and name not in of:
            raise SystemExit(f"Nicht mehr im Paket: {name}")
        version = "BOM " + bom if starts_ == ["androidx."] else of[name][0].rsplit(":", 1)[1] if starts_ else ""
        if name == "Guava":
            version = next(l for l in of[name] if ":guava:" in l).rsplit(":", 1)[1]
        entries.append((name, version, license_, text, use))
    return entries, listed


def main():
    android, listed = shipped_android()
    texts = {
        "GPL-3": Path("/usr/share/common-licenses/GPL-3").read_text(encoding="utf-8"),
        "Apache-2.0": Path("/usr/share/common-licenses/Apache-2.0").read_text(encoding="utf-8"),
        "libyuv": LIBYUV,
        "checker": (ROOT / "tools" / "lizenzen" / "checker-framework.txt").read_text(encoding="utf-8"),
        "qrcodegen": qrcodegen_text(),
    }
    texts = {name: reflow(text) for name, text in texts.items()}
    entry = lambda e: dict(zip(("name", "version", "license", "text", "use"), e))
    data = {
        "app": {"name": "LiNotes", "license": "GPL-3.0-or-later", "text": "GPL-3", "copyright": "© 2026 LiSoftware"},
        "android": [entry(e) for e in android],
        "bestandteile": listed,
        "ubuntu": [entry(e) for e in SHIPPED + UBUNTU],
        "texts": texts,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(android)} Android, {len(data['ubuntu'])} Ubuntu, {len(texts)} Lizenztexte, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
