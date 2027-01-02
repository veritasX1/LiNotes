"""Löschen verwirft keinen Text, der inzwischen dazukam (Karte e83048c3): python3 tests/test_delete_conflict.py"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import register  # noqa: E402
from linotes_server.app import create_app  # noqa: E402

KINDS = ("note", "card", "item", "column", "list", "board", "folder", "plan")


def start():
    app = create_app(tempfile.mkdtemp())
    client = app.test_client()
    person = register(client, app, "erika", "Erika")[2]

    def send(object_id, kind, **change):
        answer = client.post("/api/sync", json={"changes": [{"id": object_id, "kind": kind, **change}]}, headers=person)
        return answer.json["results"][0]

    def text(object_id):
        answer = client.get(f"/api/objects/{object_id}", headers=person).json
        return None if answer["deleted"] else answer["data"]["m"]
    return send, text


def test_delete_of_an_older_version():
    send, text = start()
    for kind in KINDS:
        name = "x-" + kind
        first = send(name, kind, data={"m": "alt"}, strict=True)["version"]
        second = send(name, kind, data={"m": "neu"}, base=first, strict=True)["version"]
        late = send(name, kind, deleted=True, base=first, strict=True)
        assert (late["status"], late["version"], text(name)) == ("conflict", second, "neu"), (kind, late)
        # Asked again with the version it knows now: an app that does not know the new answer gets its way, and nobody waits for ever.
        assert send(name, kind, deleted=True, base=second, strict=True)["status"] == "ok" and text(name) is None, kind
        # Both deleted it: nothing to settle.
        assert send(name, kind, deleted=True, base=first, strict=True)["status"] == "ok", kind


def test_older_apps_delete_as_before():
    send, text = start()
    for kind in KINDS:
        name = "y-" + kind
        first = send(name, kind, data={"m": "alt"})["version"]
        send(name, kind, data={"m": "neu"}, base=first)
        assert send(name, kind, deleted=True, base=first)["status"] == "ok" and text(name) is None, kind


def test_deleted_first_written_later():
    send, text = start()
    first = send("z", "card", data={"m": "alt"}, strict=True)["version"]
    send("z", "card", deleted=True, base=first, strict=True)
    assert send("z", "card", data={"m": "neu"}, base=first, strict=True)["status"] == "ok" and text("z") == "neu"


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print("ok   ", name)
