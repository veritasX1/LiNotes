"""Auf dem Server wird eine ältere Sicherung eingespielt (Karte e7b89296): Was die Geräte danach geschrieben haben, kommt wieder auf den Server,
und was dort inzwischen entstand, auf die Geräte. Echter Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_aeltere_sicherung.py"""

import os
import shutil
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_rejected  # noqa: E402
from test_rejected import Net, TMP, engine, register  # noqa: E402

from linotes import api, sync, vault  # noqa: E402
from linotes_server.app import create_app  # noqa: E402

COUNT = [0]
sync.REWIND_PAUSE = 0


class Host:
    """One server: [backup] as backup.sh does it, [restore] puts it back and starts the service."""
    def __init__(self):
        COUNT[0] += 1
        self.folder = os.path.join(TMP, f"host-{COUNT[0]}")
        self.start()

    def start(self):
        self.app = test_rejected.APP = create_app(self.folder)
        test_rejected.CLIENT = self.app.test_client()

    def backup(self, to="sicherung"):
        place = f"{self.folder}-{to}"
        shutil.copytree(os.path.join(self.folder, "files"), os.path.join(place, "files"))
        with sqlite3.connect(os.path.join(self.folder, "linotes.db")) as source, sqlite3.connect(os.path.join(place, "linotes.db")) as target:
            source.backup(target)

    def restore(self, name="sicherung", sessions=True):
        self.folder = shutil.copytree(f"{self.folder}-{name}", f"{self.folder}-wieder")
        if not sessions:
            with sqlite3.connect(os.path.join(self.folder, "linotes.db")) as db:
                db.execute("DELETE FROM sessions")
        self.start()


class Person:
    def __init__(self, name):
        self.name = f"{name}{COUNT[0]}"
        self.answer, self.account = register(self.name)
        self.devices = 0

    def device(self):
        self.devices += 1
        made = engine(f"{self.name}-{self.devices}")
        made.sign_in("http://test", Net("http://test").login(self.name, self.account.auth, "test"), self.account)
        settle(made)
        return made


def settle(*engines):
    """What the two loops do, until nothing is left to do."""
    for _round in range(6):
        for one in engines:
            for call in (one.pull_once, one.push_once):
                used = one.api.token
                try:
                    call()
                except api.ApiError as error:
                    assert error.status == 401 and one.sign_in_again(used), error
                    call()


def body(*lines):
    return {"body": [{"t": "body", "x": line} for line in lines]}


def note(one, *lines):
    return one.put("note", dict(body(*lines), folder=f"notes-{one.user_id}"), notify=False)["id"]


def write(one, object_id, *lines):
    obj = one.get(object_id)
    one.put(obj["kind"], dict(obj["data"], **body(*lines)), obj.get("share"), object_id, notify=False)


def notes(one):
    return sorted(" / ".join(block.get("x", "") for block in obj["data"].get("body", [])) for obj in one.objects("note"))


def quiet(*engines):
    """Everything has arrived, and the next pull does not begin anew."""
    for one in engines:
        assert one.unsent() == 0, one.state["pending"]
        answer = one.api.pull(one.state["cursor"], 0, one.state["epochs"], one.seen())
        assert "rewound" not in answer and not answer["objects"], answer


def what_came_after_the_backup(sessions, restarted, overtaken):
    host = Host()
    erika = Person("erika")
    one = erika.device()
    a, gone = note(one, "A alt"), note(one, "W gelöscht")
    note(one, "Immer gleich")
    settle(one)
    host.backup()
    if restarted:
        host.start()
    write(one, a, "A neu")
    note(one, "B danach")
    one.delete(gone)
    settle(one)
    if restarted:
        host.start()
        write(one, a, "A ganz neu")
        settle(one)
    note(one, "C noch offen")
    host.restore(sessions=sessions)
    two = erika.device()          # knows only the backup: what was deleted after it is still there
    assert notes(two) == ["A alt", "Immer gleich", "W gelöscht"]
    for number in range(8 if overtaken else 1):
        note(two, f"D{number}")
    settle(two)
    if overtaken:
        assert host.app.store.current_version() > one.seen()
    settle(one, two)
    expected = sorted(["A ganz neu" if restarted else "A neu", "B danach", "C noch offen", "Immer gleich",
                       *(f"D{number}" for number in range(8 if overtaken else 1))])
    assert notes(one) == expected, notes(one)
    assert notes(two) == expected, notes(two)
    quiet(one, two)
    host.start()
    settle(one, two)
    assert notes(one) == notes(two) == expected
    quiet(one, two)


def both_wrote_on():
    host = Host()
    erika = Person("erika")
    one = erika.device()
    a, same, gone = note(one, "A alt"), note(one, "S alt"), note(one, "G alt")
    settle(one)
    three = erika.device()
    host.backup()
    write(one, a, "A vom ersten Gerät")
    write(one, same, "S neu")
    write(one, gone, "G neu")
    settle(one, three)
    write(one, a, "A vom ersten Gerät, noch offen")
    host.restore()
    two = erika.device()
    write(two, a, "A vom zweiten Gerät")
    two.delete(gone)
    settle(two)
    settle(three)          # sends the same S again
    settle(one, two, three)
    for device in (one, two, three):
        text = "\n".join(notes(device))
        assert "A vom ersten Gerät, noch offen" in text and "A vom zweiten Gerät" in text and "G neu" in text, text
        assert text.count("S neu") == 1 and "S alt" not in text, text
    assert notes(one) == notes(two) == notes(three)
    quiet(one, two, three)


def shared_after_the_backup():
    """Die Freigabe gibt es auf dem Server nicht mehr: Bei Max bleibt alles stehen, bis Erikas Gerät sie wieder überträgt."""
    host = Host()
    erika, max_ = Person("erika"), Person("max")
    one, other = erika.device(), max_.device()
    settle(one, other)
    host.backup()
    a, mine = note(one, "Geteilt"), note(other, "Nur Max")
    settle(one, other)
    one.set_sharing(a, [other.user_id])
    settle(one, other)
    share = other.get(a)["share"]
    b = other.put("note", dict(body("Von Max dazu"), folder=one.get(a)["data"]["folder"]), share, notify=False)["id"]
    settle(other, one)
    assert "Geteilt" in notes(other) and "Von Max dazu" in notes(one)
    host.restore()
    write(other, a, "Geteilt", "Zeile von Max")
    settle(other)
    assert notes(other) == ["Geteilt / Zeile von Max", "Nur Max", "Von Max dazu"], notes(other)
    assert not other.rejected()
    settle(one)
    settle(other, one)
    for device in (one, other):
        text = "\n".join(notes(device))
        assert "Geteilt / Zeile von Max" in text and text.count("Von Max dazu") == 1 and "Konflikt" not in text, text
    assert one.get(a)["owner"] == one.user_id and other.get(a)["owner"] == one.user_id and other.get(b)["share"] == share
    assert not other.state["lost_shares"] and mine
    quiet(one, other)
    # Beendet und danach die ältere Sicherung: Erikas Gerät beendet sie von selbst wieder, ehe es Neues überträgt.
    host.backup("geteilt")
    one.set_sharing(a, [])
    settle(one, other)
    write(one, a, "Nur noch für Erika")
    one.delete(b) if one.get(b) else None
    settle(one)
    host.restore("geteilt")
    settle(other)
    assert "erika" not in "\n".join(notes(other)).lower()
    settle(one)
    settle(other, one)
    assert "Nur noch für Erika" in notes(one) and "Nur noch für Erika" not in "\n".join(notes(other)), notes(other)
    assert other.user_id not in one.share_members(one.get(a).get("share"))
    quiet(one, other)
    share = one.set_sharing(a, [other.user_id])
    settle(one, other)
    assert "Nur noch für Erika" in notes(other)
    # Beendet Erika die Freigabe wirklich, verschwindet es bei Max wie immer.
    one.set_sharing(a, [])
    settle(one, other)
    assert "Geteilt" not in "\n".join(notes(other))


def pictures_and_the_notes_password():
    host = Host()
    erika = Person("erika")
    one = erika.device()
    note(one, "Da")
    settle(one)
    host.backup()
    reference = one.upload_file(b"Bild", None)
    picture = one.put("note", {"body": [{"t": "image", "f": reference}], "folder": f"notes-{one.user_id}"}, notify=False)["id"]
    data, key = vault.create_vault("geheim", "Hund")
    one.put("vault", data, None, f"vault-{one.user_id}", notify=False)
    locked = one.put("note", {"enc": vault.seal(key, body("Gesperrt")), "title": "x"}, notify=False)["id"]
    settle(one)
    host.restore()
    settle(one)
    two = erika.device()
    settle(one, two)
    block = two.get(picture)["data"]["body"][0]
    assert two.fetch_file(block["f"]).read_bytes() == b"Bild"
    kept = two.get(f"vault-{two.user_id}")["data"]
    assert vault.open_any(vault.unlock(kept, "geheim"), two.get(locked)["data"]["enc"], kept)["body"][0]["x"] == "Gesperrt"
    quiet(one, two)


def deletions_go_out_again():
    """Gelöschtes bleibt gelöscht, auch in Geteiltem – außer dort wurde seitdem weitergeschrieben. Was nur die Freigabe verließ, hat niemand gelöscht."""
    host = Host()
    erika, max_ = Person("erika"), Person("max")
    one, other = erika.device(), max_.device()
    settle(one, other)
    folder = one.put("folder", {"name": "Haus"}, notify=False)["id"]
    first, second, third = (one.put("note", dict(body(text), folder=folder), notify=False)["id"] for text in ("Weg", "Weitergeschrieben", "Bleibt"))
    one.set_sharing(folder, [other.user_id])
    settle(one, other)
    assert len(notes(other)) == 3
    host.backup()
    other.delete(first)
    one.delete(second)
    settle(other, one)
    settle(other)
    host.restore()
    two = erika.device()
    write(two, second, "Weitergeschrieben, danach")
    settle(two)
    settle(one, other, two)
    for device in (one, other, two):
        assert notes(device) == ["Bleibt", "Weitergeschrieben, danach"], notes(device)
    quiet(one, other, two)
    # Max verliert den Zugriff, danach die ältere Sicherung: Max' Gerät löscht Erikas Notizen nicht.
    host.backup("zugriff")
    one.set_sharing(folder, [])
    settle(one, other)
    assert notes(other) == []
    host.restore("zugriff")
    settle(other)
    settle(one, two)
    settle(other)
    assert notes(one) == notes(two) == ["Bleibt", "Weitergeschrieben, danach"] and notes(other) == [], notes(other)
    assert third


def the_backup_is_older_than_all_known_starts():
    host = Host()
    one = Person("erika").device()
    a = note(one, "A alt")
    settle(one)
    host.backup()
    write(one, a, "A neu")
    note(one, "B danach")
    settle(one)
    for _start in range(25):
        host.start()
        settle(one)
    assert len(one.state["epochs"]) == 20
    host.restore()
    settle(one)
    assert notes(one) == ["A neu", "B danach"]
    quiet(one)


def sending_comes_first():
    """Die Sendeschleife ist vor der Abrufschleife dran: Der Server nimmt nichts aus der alten Zeit an, ehe alles neu eingelesen ist."""
    host = Host()
    erika = Person("erika")
    one = erika.device()
    a = note(one, "A alt")
    settle(one)
    host.backup()
    write(one, a, "A neu")
    settle(one)
    write(one, a, "A neu, noch offen")
    host.restore()
    two = erika.device()
    write(two, a, "A vom zweiten Gerät")
    settle(two)
    one.push_once()
    assert one.older_backup
    # Meldet der Server gleich noch einmal einen Rückfall, liest das Gerät nicht sofort wieder alles ein.
    sync.REWIND_PAUSE = 60
    try:
        one.read_again(0, "x")
        raise AssertionError("sofort wieder alles gelesen")
    except api.ApiError as error:
        assert error.code == "rewound-again"
    finally:
        sync.REWIND_PAUSE = 0
    settle(one, two)
    for device in (one, two):
        text = "\n".join(notes(device))
        assert "A neu, noch offen" in text and "A vom zweiten Gerät" in text, text
    quiet(one, two)


def older_servers_and_apps():
    """Ein Server bis 2.1 nennt keine Kennung, eine App bis 2.6 fragt nicht danach: Es bleibt, wie es war."""
    host = Host()
    one = Person("erika").device()
    note(one, "A")
    settle(one)
    answer = Net("http://test", one.api.token).request("GET", "/api/sync?since=999")
    assert answer["cursor"] == 999 and "rewound" not in answer
    assert Net("http://test", one.api.token).request("POST", "/api/sync", {"changes": []})["results"] == []
    # Zum ersten Mal mit 2.7, und der Server war schon vorher zurückgefallen
    host.backup()
    note(one, "B danach")
    settle(one)
    one.state["epochs"] = []
    host.restore()
    settle(one)
    assert notes(one) == ["A", "B danach"]
    quiet(one)


for sessions in (True, False):
    for restarted in (True, False):
        for overtaken in (True, False):
            what_came_after_the_backup(sessions, restarted, overtaken)
            print("ok: nach der Sicherung", dict(Anmeldung=sessions, Neustart=restarted, Überholt=overtaken), flush=True)
for check in (both_wrote_on, shared_after_the_backup, pictures_and_the_notes_password, deletions_go_out_again, sending_comes_first,
              the_backup_is_older_than_all_known_starts, older_servers_and_apps):
    check()
    print("ok:", check.__name__, flush=True)
os._exit(0)
