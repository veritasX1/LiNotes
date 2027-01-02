"""Eine Antwort, die nach einem Wechsel des Accounts eintrifft, landet nicht im neuen Stand (Karte 72d425ec).
Echter Server im selben Prozess, erfundene Konten, kein Fenster: python3 tests/test_late_answer.py"""

import threading

import test_rejected as t
from linotes import sync


def left(engine):
    """What Abmelden and signing in elsewhere do to the state – nothing is deleted here."""
    with engine.lock:
        engine.state, engine.plain, engine.share_keys = sync.empty_state("http://anderswo"), {}, {}
        engine.api = engine.account = engine.identity = None


def late(engine, call, meanwhile):
    """The server's answer to [call] only arrives after [meanwhile]."""
    real = getattr(engine.api, call)

    def slow(*given, **more):
        answer = real(*given, **more)
        meanwhile()
        return answer
    setattr(engine.api, call, slow)


def quietly(call):
    try:
        call()          # the loops go on after an error, and the next save writes what is in the state
    except AttributeError as error:
        print("Fehler:", error)


def note(engine, text):
    return engine.put("note", {"folder": f"notes-{engine.user_id}", "created": 1, "modified": 1, "body": [{"t": "title", "x": text}]}, notify=False)["id"]


def main():
    one = t.person("erika")
    one.sync_now()
    note(one, "Geheim")
    one.push_once()
    clean = sync.empty_state("http://anderswo")
    late(one, "pull", lambda: left(one))
    one.state["cursor"] = 0
    quietly(one.pull_once)
    assert one.state == clean, [user["name"] for user in one.state["users"]]

    two = t.person("max")
    two.sync_now()
    note(two, "Auch geheim")
    late(two, "push", lambda: left(two))
    quietly(two.push_once)
    assert two.state == clean, list(two.state["remote"])

    # the loops of before end, also when the next account begins at once
    three = t.person("paula")
    seen, go = [], threading.Event()
    three.push_loop = three.channel_loop = three.repair_files = lambda: None

    def pull_once(wait=0):
        seen.append(threading.current_thread())
        go.wait(5)
    three.pull_once = pull_once
    three.start()
    t_until(lambda: seen)
    three.stop()
    three.start()
    t_until(lambda: len(set(seen)) == 2)
    first, second = seen[0], next(thread for thread in seen if thread is not seen[0])
    go.set()
    first.join(3)
    assert not first.is_alive() and second.is_alive(), "die Schleife von vorher läuft weiter"
    three.stop()

    # signed out with an earlier version, and the answer came back: the next start clears it away
    late_one = sync.SyncEngine()
    late_one.state = dict(sync.empty_state("http://anderswo"), users=[{"id": 1, "name": "Erika"}], remote={"n": {"id": "n", "kind": "note"}}, cursor=7)
    late_one.save()
    again = sync.SyncEngine()
    assert again.state["users"] and not again.restore()
    assert again.state == sync.empty_state() and "Erika" not in again.path.read_text() and "anderswo" not in again.path.read_text()
    print("ok – Späte Antworten")


def t_until(what):
    import time
    for _ in range(100):
        if what():
            return
        time.sleep(0.05)
    raise AssertionError("nicht eingetreten")


if __name__ == "__main__":
    main()
