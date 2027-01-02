#!/bin/bash
# LiNotes-Server installieren (Debian, Ubuntu, Raspberry Pi OS).
#
#   sudo ./install.sh notizen.example.org [/pfad/zu/den/daten] [neu]
#
# Richtet ein: Systembenutzer „linotes“, Programm in /opt/linotes (Python-venv),
# Daten standardmäßig in /var/lib/linotes, systemd-Dienst, nginx mit HTTPS
# (Let's Encrypt), nächtliche Sicherung – und gibt den ersten Einladungscode aus.
# Das Skript darf mehrfach laufen (z. B. für Updates): Datenverzeichnis, HTTPS und
# eigene Änderungen an der nginx-Datei bleiben dann, wie sie sind. Vor dem Neustart
# wird gesichert, und ein abgelaufenes Zertifikat von Let's Encrypt wird erneuert.
# Gab es für die Domain schon HTTPS, aber in den Daten steht kein Account, hält es an,
# bevor es etwas ändert. Nur mit „neu“ am Ende geht es dann trotzdem weiter.
set -euo pipefail

DOMAIN="${1:-}"
NEW=""
if [ "$#" -gt 1 ] && [ "${@: -1}" = neu ]; then NEW=1; set -- "${@:1:$#-1}"; fi
APP=/opt/linotes
UNIT=/etc/systemd/system/linotes.service
SITE=/etc/nginx/sites-available/linotes
# Beim Update ohne Angabe gilt das Verzeichnis von bisher, sonst stünde der Server mit leeren Daten da.
DATA="${2:-$(sed -n 's/^Environment="\{0,1\}LINOTES_DATA=\([^"]*\)"\{0,1\}$/\1/p' "$UNIT" 2>/dev/null | tail -n 1 || true)}"
DATA="${DATA:-/var/lib/linotes}"
PORT=8430
HERE="$(cd "$(dirname "$0")" && pwd)"

if [ -z "$DOMAIN" ]; then
    echo "Aufruf: sudo $0 <domain> [datenverzeichnis] [neu]"
    echo "Die Domain muss schon auf diesen Rechner zeigen (Port 80 und 443 offen)."
    exit 1
fi
if [ "$(id -u)" != 0 ]; then
    echo "Bitte mit sudo ausführen."
    exit 1
fi

# Leerzeichen sind in Ordnung, diese Zeichen hätten in den systemd-Dateien oder in backup.sh eine eigene Bedeutung.
case "$DATA" in
    *[\"\'\\\$\`%]* | *$'\n'*) echo "Im Pfad zum Datenverzeichnis dürfen diese Zeichen nicht vorkommen: \" ' \\ \$ \` %"; exit 1 ;;
    /*) ;;
    *) echo "Gib das Datenverzeichnis als ganzen Pfad an, zum Beispiel /var/lib/linotes."; exit 1 ;;
esac

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

UPDATE=""
[ ! -e "$DATA/linotes.db" ] || UPDATE=1

certificate() { sed -n 's/^[[:space:]]*ssl_certificate[[:space:]]\{1,\}"\{0,1\}\([^";]*\)"\{0,1\};.*/\1/p' "$SITE" 2>/dev/null | head -n 1; }
ours() { [[ "$(certificate)" == /etc/letsencrypt/* ]]; }
expired() { [ -e "$(certificate)" ] && ! openssl x509 -checkend 0 -noout -in "$(certificate)" >/dev/null 2>&1; }
https_ready() { grep -q "^[[:space:]]*ssl_certificate[[:space:]]" "$SITE" 2>/dev/null; }
same_domain() { grep -Eq "^[[:space:]]*server_name[[:space:]]([^;]*[[:space:]])?${DOMAIN//./\\.}([[:space:]][^;]*)?;" "$SITE" 2>/dev/null; }

# Gab es hier schon HTTPS, gab es wohl auch Accounts. Fehlen sie, stimmt vermutlich der Datenordner nicht. Eine erste Installation, bei der
# HTTPS noch fehlt, läuft weiter.
accounts() {
    python3 - "$DATA/linotes.db" 2>/dev/null <<'PY'
import pathlib, sqlite3, sys
uri = pathlib.Path(sys.argv[1]).absolute().as_uri()
for mode in "mode=ro", "immutable=1":          # nur lesen: Hier entsteht keine Datei, die dem Dienst dann nicht gehört
    try:
        print(sqlite3.connect(f"{uri}?{mode}", uri=True).execute("SELECT count(*) FROM users").fetchone()[0])
        break
    except sqlite3.Error:
        pass
else:
    print("unlesbar")
PY
}
reached_before() { [ -e "/etc/letsencrypt/live/$DOMAIN" ] || { https_ready && same_domain; }; }
if [ -z "$NEW" ] && reached_before; then
    FOUND="$(accounts || true)"
    if [ -s "$DATA/linotes.db" ] && { [ -z "$FOUND" ] || [ "$FOUND" = unlesbar ]; }; then
        echo "Angehalten, am Server ist nichts geändert: Die Datenbank $DATA/linotes.db lässt sich nicht lesen. Vielleicht ist sie beschädigt, oder die Festplatte hat ein Problem. Der Ordner selbst ist richtig."
        exit 1
    fi
    if [ "${FOUND:-0}" = 0 ] || [ "$FOUND" = unlesbar ]; then
        cat <<EOF
Angehalten, am Server ist nichts geändert: In $DATA gibt es keinen Account.
Deine Notizen liegen wohl in einem anderen Ordner. Schließ deine Festplatte an, falls du eine benutzt, und such ihn:
  sudo find / -name linotes.db -not -path "$DATA/*" 2>/dev/null
Dann gib den Befehl noch einmal ein, mit dem gefundenen Ordner am Ende, aber ohne /linotes.db:
  curl -fsSL https://lisoftware.de/linotes/install-server.sh | sudo bash -s $DOMAIN /dein/ordner
Hatte hier noch nie jemand einen Account? Dann häng neu an den Befehl an.
EOF
        exit 1
    fi
fi

say "1/6 Pakete"
apt-get update -qq
apt-get install -y -qq python3 python3-venv rsync curl nginx certbot python3-certbot-nginx sqlite3 >/dev/null

say "2/6 Benutzer und Verzeichnisse"
id linotes >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin linotes
mkdir -p "$APP" "$DATA" "$DATA-backup"
rsync -a --delete --exclude tests --exclude __pycache__ --exclude venv --exclude install.sh "$HERE/" "$APP/"
chown -R root:root "$APP"
chown linotes:linotes "$DATA" "$DATA-backup"
chmod 700 "$DATA" "$DATA-backup"

say "3/6 Python-Umgebung"
[ -d "$APP/venv" ] || python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install -q --upgrade pip
"$APP/venv/bin/pip" install -q -r "$APP/requirements.txt"
# linotes_server.admin soll in jedem Ordner gefunden werden: Der Befehl der Website läuft in einem fremden.
"$APP/venv/bin/python" -c 'import pathlib, site, sys; pathlib.Path(site.getsitepackages()[0], "linotes.pth").write_text(sys.argv[1] + "\n")' "$APP"

say "4/6 Dienst"
cat > "$UNIT" <<EOF
[Unit]
Description=LiNotes-Server (Ende-zu-Ende verschlüsselte Notizen)
After=network.target
RequiresMountsFor="$DATA"

[Service]
User=linotes
WorkingDirectory=$APP
Environment="LINOTES_DATA=$DATA"
ExecStart=$APP/venv/bin/gunicorn --workers 1 --threads 24 --timeout 90 --bind 127.0.0.1:$PORT --error-logfile - wsgi:app
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths="$DATA"
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF

cat > "$APP/backup.sh" <<EOF
#!/bin/bash
# Tägliche Sicherung: konsistente Kopie der Datenbank (14 Tage) und der Dateien.
# Tipp: $DATA-backup auf eine zweite Festplatte legen.
# Mit einem Namen als Angabe entsteht eine eigene Kopie daneben (install.sh vor einem Update).
set -euo pipefail
day="\${1:-\$(date +%F)}"
$APP/venv/bin/python - "$DATA/linotes.db" "$DATA-backup/linotes-\$day.db" <<'PY'
import sqlite3, sys
source = sqlite3.connect(sys.argv[1])
target = sqlite3.connect(sys.argv[2])
source.backup(target)
target.close()
PY
chmod 600 "$DATA-backup/linotes-\$day.db"
mkdir -p "$DATA/files"
rsync -a --delete "$DATA/files/" "$DATA-backup/files/"
find "$DATA-backup" -maxdepth 1 -name "linotes-*.db" -mtime +14 -delete
EOF
chmod 755 "$APP/backup.sh"
cat > /etc/systemd/system/linotes-backup.service <<EOF
[Unit]
Description=LiNotes-Sicherung

[Service]
Type=oneshot
User=linotes
ExecStart=$APP/backup.sh
EOF
cat > /etc/systemd/system/linotes-backup.timer <<EOF
[Unit]
Description=LiNotes-Sicherung jede Nacht

[Timer]
OnCalendar=*-*-* 03:40
Persistent=true

[Install]
WantedBy=timers.target
EOF
if [ -n "$UPDATE" ]; then
    # Erst sichern, dann den neuen Stand an die Daten lassen. Der alte läuft bis hierher weiter.
    runuser -u linotes -- "$APP/backup.sh" "vor-update-$(date +%F-%H%M%S)" \
        || { echo "Die Sicherung vor dem Update ist fehlgeschlagen. Der Server läuft mit dem bisherigen Stand weiter. Ist in $DATA-backup noch Platz?"; exit 1; }
fi
if [ -z "$UPDATE" ]; then
    # Der Dienst startet nicht ohne Daten (wsgi.py). Nur hier entstehen sie neu.
    sudo -u linotes env LINOTES_DATA="$DATA" "$APP/venv/bin/python" -m linotes_server.admin init >/dev/null
fi
systemctl daemon-reload
systemctl enable --now linotes.service linotes-backup.timer >/dev/null
systemctl restart linotes.service

say "5/6 nginx und HTTPS"
# Mit HTTPS für diese Domain bleibt die Datei, wie sie ist. Neu geschrieben hätte sie nur Port 80.
# Fehlt das Zertifikat von Let's Encrypt ganz, käme nginx damit nicht hoch: dann neu schreiben und neu holen.
if https_ready && same_domain && { [ -e "$(certificate)" ] || ! ours; }; then
    echo "Die nginx-Datei mit HTTPS bleibt unverändert."
else
[ ! -e "$SITE" ] || cp -p --backup=numbered "$SITE" "$SITE.vorher"
cat > "$SITE" <<EOF
# LiNotes-API. Kein Zugriffsprotokoll. Fehler und falsche Anmeldungen werden mit Netzadresse aufgeschrieben.
server {
    listen 80;
    listen [::]:80;
    server_name $DOMAIN;
    access_log off;
    client_max_body_size 30m;
    add_header Referrer-Policy "no-referrer" always;
    add_header X-Content-Type-Options "nosniff" always;

    location /api/ {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_read_timeout 75s;
        proxy_buffering off;
    }

    location / {
        return 404;
    }
}
EOF
fi
ln -sf "$SITE" /etc/nginx/sites-enabled/linotes
nginx -t -q || { echo "nginx nimmt seine Einstellungen nicht an, der Grund steht darüber. Bis das behoben ist, gelten die bisherigen weiter."; exit 1; }
systemctl reload nginx
if ! https_ready || { expired && ours; }; then
    # Ein gültiges Zertifikat trägt certbot nur wieder ein, es holt kein neues. Ein abgelaufenes erneuert es.
    certbot --nginx -d "$DOMAIN" --keep-until-expiring --redirect --non-interactive --agree-tos --register-unsafely-without-email \
        || true            # am Ende steht, was fehlt
fi

say "6/6 Prüfen"
sleep 2
if curl -fsS "http://127.0.0.1:$PORT/api/health" | grep -q '"protocol":2'; then
    echo "Der Server läuft."
else
    echo "Der Server antwortet nicht – siehe: journalctl -u linotes"
    exit 1
fi

# Kein „Fertig!“, solange die Apps den Server nicht erreichen.
DONE=""
if ! https_ready || { expired && ours; }; then
    if https_ready; then
        printf '\nDas HTTPS-Zertifikat ist abgelaufen. Ohne gültiges Zertifikat erreichen die Apps den Server nicht.\n'
    else
        printf '\nHTTPS ist noch nicht eingerichtet. Ohne HTTPS erreichen die Apps den Server nicht.\n'
    fi
    printf 'Zeigt die Domain auf diesen Rechner, und sind Port 80 und 443 offen? Dann gib den Befehl noch einmal ein.\n'
elif expired; then
    printf '\nDas HTTPS-Zertifikat ist abgelaufen. Ohne gültiges Zertifikat erreichen die Apps den Server nicht.\nErsetze es hier durch ein neues:\n\n  %s\n' "$(certificate)"
else
    DONE=1
fi

# Ohne Account kommt niemand ohne Einladungscode hinein, auch wenn die Datenbank schon da war.
if [ -n "$UPDATE" ] && [ "$(accounts || true)" != 0 ]; then
    [ -z "$DONE" ] || printf '\nFertig! Der Server ist auf dem neuen Stand.\n'
    exit 0
fi
[ -z "$DONE" ] || printf '\nFertig!\n'

INVITE=$(sudo -u linotes env LINOTES_DATA="$DATA" "$APP/venv/bin/python" -m linotes_server.admin invite)
cat <<EOF

  Serveradresse für die Apps:  $DOMAIN
  Erster Einladungscode:       $INVITE

In der App die Serveradresse eingeben, „Neuen Account erstellen“ wählen und den
Code eingeben. Weitere Einladungen gibt es danach direkt in der App oder mit:

  sudo -u linotes env "LINOTES_DATA=$DATA" $APP/venv/bin/python -m linotes_server.admin invite

Der Server speichert nur verschlüsselte Daten – auch du als Betreiber kannst
die Notizen deiner Nutzer nicht lesen.
EOF
