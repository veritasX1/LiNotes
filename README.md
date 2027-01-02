# LiNotes

Notizen, Listen, Aufgaben und Pläne für **Android** und **Ubuntu** – Ende-zu-Ende verschlüsselt,
auf deinem eigenen Server oder ganz ohne. So einfach wie Apples Notizen, aber die Daten bleiben bei dir.

**Website, Downloads und Hilfe:** https://lisoftware.de/linotes/
**Eigener Server in einem Befehl:** https://lisoftware.de/linotes/server.html

## Funktionen

- Notizen mit Überschriften, Checklisten, Tabellen, Rechnen (`=`), Fotos, PDFs, Audioaufnahmen,
  Verlinkungen (`>>`), @-Erwähnungen, einklappbaren Abschnitten, Markierungen und gesperrten Notizen
- Listen mit automatischer Sortierung nach Warengruppe
- Aufgaben-Boards, auf Wunsch als Entwicklungsprojekt mit Auswirkungsanalyse, Verifikation,
  verknüpften Commits und Traceability-Matrix
- Pläne als Raster (Stunden-, Dienst-, Putzplan mit Rotation) oder Zeitstrahl (Projektplan)
- Teilen mit verifizierten Personen; alles wird auf dem Gerät verschlüsselt (AES-256-GCM, P-256),
  der Server sieht nur unlesbare Daten – siehe [docs/SECURITY.md](docs/SECURITY.md)

## Aufbau

| Ordner | Inhalt |
|---|---|
| `android/` | Android-App (Kotlin, Jetpack Compose) |
| `linux/` | Ubuntu-App (Python, GTK 4, libadwaita) |
| `server/` | Server (Python, Flask, SQLite) mit Installer `install.sh` |
| `homepage/` | Website |
| `tools/` | Hilfswerkzeuge (Kommandozeilen-Client, Screenshot-Skript) |

## Ubuntu installieren

LiNotes nutzt diese Pakete aus Ubuntu:

```
sudo apt install python3-gi python3-gi-cairo python3-cairo python3-cryptography gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-secret-1 gir1.2-gstreamer-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good poppler-utils gtk-update-icon-cache
```

Danach `linux/install.sh` starten. Das Skript legt alles im eigenen Ordner des Nutzers an und installiert keine Pakete.

## Tests

```sh
for t in linux/tests/test_*.py; do python3 "$t"; done     # Ubuntu-App
cd android && ./gradlew testDebugUnitTest                  # Android-App
```

## Lizenz

© 2026 LiSoftware. Entwickelt in Schleswig-Holstein.

LiNotes ist freie Software: Du kannst sie unter den Bedingungen der
[GNU General Public License, Version 3](LICENSE) weitergeben und verändern.
LiNotes wird ohne jede Gewährleistung bereitgestellt.

LiNotes ist ein unabhängiges Projekt und steht in keiner Verbindung zu Apple Inc.
