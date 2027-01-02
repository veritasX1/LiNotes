"""Administration from the command line.

    python -m linotes_server.admin init        create an empty data directory (install.sh does)
    python -m linotes_server.admin invite      create a one-time invite code
    python -m linotes_server.admin users       list accounts
    python -m linotes_server.admin sessions    list signed-in devices
    python -m linotes_server.admin delete NAME delete an account and all it owns

There are no passwords: accounts are created in the app with an invite
code and are protected by keys that never leave the devices.
"""

import os
import sys
import datetime

from .store import Store


def main(argv):
    data = os.environ.get("LINOTES_DATA", "./data")
    command = argv[1] if len(argv) > 1 else ""
    if command != "init" and not os.path.isfile(os.path.join(data, "linotes.db")):
        print(f"In {data} liegen keine Daten von LiNotes. Gib mit LINOTES_DATA den Datenordner an.", file=sys.stderr)
        return 1
    store = Store(data)
    if command == "init":
        pass
    elif command == "invite":
        print(store.create_invite())
    elif command == "users":
        for user in store.users():
            print(user["id"], user["username"], user["name"])
    elif command == "sessions":
        for user in store.users():
            for session in store.sessions(user["id"]):
                seen = datetime.datetime.fromtimestamp(session["seen"]).strftime("%Y-%m-%d %H:%M")
                print(user["username"], "|", session["device"], "| zuletzt", seen)
    elif command == "delete" and len(argv) == 3:
        if not store.delete_user(argv[2]):
            print("Unbekannter Account:", argv[2])
            return 1
        print("Gelöscht:", argv[2])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
