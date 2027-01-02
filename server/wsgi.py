import os
import sys

from linotes_server.app import create_app

# Nur install.sh legt Daten neu an. Fehlen sie hier, ist zum Beispiel die Festplatte nicht eingehängt. Dann startet der Dienst nicht,
# und systemd versucht es von selbst wieder.
DATA = os.environ.get("LINOTES_DATA", "./data")
if not os.path.isfile(os.path.join(DATA, "linotes.db")):
    sys.exit(f"In {DATA} liegen keine Daten von LiNotes (linotes.db fehlt). Ist die Festplatte angeschlossen und eingehängt?")

app = create_app(DATA)
