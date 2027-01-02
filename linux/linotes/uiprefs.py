"""Small per-device settings of the app (ui.json in the data folder): text size, seen mentions …"""

import json
import os

from .sync import DATA_DIR

PREFS = DATA_DIR / "ui.json"


def get(key, default=None):
    try:
        return json.loads(PREFS.read_text()).get(key, default)
    except (OSError, ValueError, AttributeError):
        return default


def put(key, value):
    try:
        prefs = json.loads(PREFS.read_text())
    except (OSError, ValueError):
        prefs = {}
    prefs[key] = value
    write(prefs)


def remove(*keys):
    try:
        prefs = json.loads(PREFS.read_text())
    except (OSError, ValueError):
        return
    if any(key in prefs for key in keys):
        write({key: value for key, value in prefs.items() if key not in keys})


def write(prefs):
    """Only for this user, and as a whole: a full disk must not leave half a file."""
    PREFS.parent.mkdir(parents=True, exist_ok=True)
    temp = PREFS.with_name("ui.tmp")
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        handle.write(json.dumps(prefs))
    os.replace(temp, PREFS)
