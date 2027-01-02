"""Kennt der Server die Anmeldung nicht mehr (leer, fremd, ältere Sicherung, Account gelöscht), bleibt auf dem Gerät alles.
Echte Server im selben Prozess, kein Netz, kein Fenster: python3 tests/test_leerer_server.py"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_rejected  # noqa: E402
from test_rejected import APP, TMP, Net, engine, person  # noqa: E402

from gi.repository import GLib  # noqa: E402
from linotes import api, e2e, sync  # noqa: E402
from linotes_server.app import create_app  # noqa: E402

RIGHT = test_rejected.CLIENT
sync.UNKNOWN_PAUSE = 0.1


def until(what, seconds=10):
    end = time.time() + seconds
    while not what() and time.time() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.01)
    return bool(what())


def titles(engine):
    return sorted(n["data"]["body"][0]["x"] for n in engine.objects("note"))


def empty(name):
    """The server after install.sh has taken an empty data directory."""
    app = create_app(os.path.join(TMP, name))
    test_rejected.CLIENT = app.test_client()
    return app


def everything(a, secret, unsent=1):
    assert a.user and a.account.secret == secret and titles(a) == ["Nur hier", "Übertragen"] and a.unsent() == unsent, (titles(a), a.unsent())


def main():
    a = person("erika")
    told = []
    a.stranger_listeners.append(lambda: told.append(a.stranger))
    a.put("note", {"body": [{"t": "body", "x": "Übertragen"}]})
    a.push_once()
    a.pull_once()

    # 1. Leerer Server, mit einer Änderung, die noch nicht übertragen ist, und laufendem Abgleich
    app = empty("leer")
    a.put("note", {"body": [{"t": "body", "x": "Nur hier"}]})
    secret = a.account.secret
    a.start()
    assert until(lambda: a.stranger), "nicht erkannt"
    until(lambda: False, 1)
    everything(a, secret)
    assert told == [True] and app.store.user_by_name("erika") is None

    # … auch nach einem Neustart
    a.stop()
    a.save()
    a = engine("erika")
    assert a.restore()
    everything(a, secret)
    assert not a.sign_in_again(a.api.token) and a.stranger

    # Der Server sperrt nach zehn falschen Anmeldungen: höchstens eine Frage je Viertelstunde, außer jemand tippt auf „Erneut versuchen“
    asked = []
    login = Net.login
    Net.login = lambda self, *args: asked.append(1) or login(self, *args)
    for _try in range(20):
        assert not a.sign_in_again(a.api.token)
    assert not asked

    # 2. Jemand anderes legt dort einen Account mit demselben Namen an: nichts löschen, nichts hochladen
    account, identity = e2e.Account.create(), e2e.Identity()
    Net("http://test").register(app.store.create_invite(), "erika", "Erika", account.auth, identity.export_sealed(account), "test")
    assert a.may_ask()
    assert not a.ask_again() and a.stranger and asked == [1]
    assert not a.may_ask()
    everything(a, secret)
    try:
        a.push_once()
        raise AssertionError("in den fremden Account geladen")
    except api.ApiError as error:
        assert error.status == 401

    # … und selbst wenn die Anmeldung gelingt, zählt der öffentliche Schlüssel. Die fremde Anmeldung wird nicht behalten.
    token = a.api.token
    for answer in ({"id": a.user_id}, "anderer"), ({"id": a.user_id + 1}, a.identity.public):
        Net.login = lambda self, *args, answer=answer: {"token": "fremd", "user": answer[0], "identity": {"pub": answer[1], "priv": {}}}
        a.signed_in_at = None
        assert not a.ask_again() and a.stranger and a.api.token == token
    Net.login = login
    everything(a, secret)

    # 3. Der richtige Ordner ist wieder da: dieselbe Anmeldung gilt weiter, und die Änderung kommt an
    test_rejected.CLIENT = RIGHT
    a.start()
    assert until(lambda: a.unsent() == 0 and not a.stranger), (a.unsent(), a.stranger)
    assert a.api.token == token
    a.stop()
    time.sleep(0.3)
    everything(a, secret, 0)

    # Keine Antwort auf die Frage sagt gar nichts
    a.api.token = "ungültig"
    for error in (api.OfflineError("weg"), api.ApiError(429, "too-many-attempts"), api.ApiError(500, "error")):
        Net.fail["/api/login"] = error
        assert not a.sign_in_again("ungültig") and not a.stranger
    Net.fail.clear()
    a.api.token = token

    # 4. Eine ältere Sicherung auf dem Server: den Account gibt es, die Anmeldung dieses Geräts nicht. Es geht von selbst weiter.
    forget_sessions()
    a.put("note", {"body": [{"t": "body", "x": "Danach"}]})
    a.start()
    assert until(lambda: a.unsent() == 0), "nicht wieder angemeldet"
    until(lambda: False, 1)
    assert a.api.token != token and not a.stranger and titles(a) == ["Danach", "Nur hier", "Übertragen"]
    assert sessions() == 1, sessions()          # eine Anmeldung, nicht eine nach der anderen
    a.stop()
    time.sleep(0.3)
    again = engine("erika")
    assert again.restore() and again.api.token == a.api.token          # auch beim nächsten Start
    again.pull_once()

    # 5. Der Account wurde am Server gelöscht: auch dann entscheidet der Mensch
    APP.store.delete_user("erika")
    told.clear()
    again.start()
    assert until(lambda: again.stranger)
    until(lambda: False, 0.5)
    again.stop()
    assert again.user and titles(again) == ["Danach", "Nur hier", "Übertragen"] and again.account.secret == secret
    # Erst „Abmelden“ auf dem Gerät selbst räumt auf.
    again.sign_out()
    assert again.user is None and not again.stranger and titles(again) == []
    print("ok – was der Server auch sagt, auf dem Gerät bleibt alles", flush=True)


def sessions():
    import sqlite3
    with sqlite3.connect(APP.store.path) as db:
        return db.execute("SELECT count(*) FROM sessions").fetchone()[0]


def forget_sessions():
    import sqlite3
    with sqlite3.connect(APP.store.path) as db:
        db.execute("DELETE FROM sessions")


main()
os._exit(0)
