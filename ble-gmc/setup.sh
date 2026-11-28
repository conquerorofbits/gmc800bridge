#!/bin/bash
# Richtet auf dem Pi die Brücke gmc800bridge zum GMC-800 ein (Bluetooth LE und WLAN/TLS).
# Aufruf auf dem Pi, im Ordner mit den Dateien: sudo bash setup.sh
#
# - /usr/local/bin/ble-gmc + ble-gmc.service (ersetzt ble-echo beim Start; ble-echo bleibt
#   installiert und lässt sich mit "systemctl start ble-echo" zurückholen); läuft als Benutzer
#   gmc800ble, nicht als root
# - udev-Regel: WLAN-LED für die Gruppe gmc800ble beschreibbar
# - udev-Regel: /dev/gmc800 für CH340 (ttyUSB*) und STM32 (ttyACM*)
# - ser2net nur noch an 127.0.0.1:3334 mit /dev/gmc800 (Sicherung: /etc/ser2net.yaml.vor-gmc800)
# - stunnel davor an Port 3333: TLS mit Kopplungscode (gmc800-tls.service, Benutzer gmc800tls,
#   /etc/gmc800-tls/). Der Code entsteht einmal beim ersten Aufruf; anzeigen mit
#   „sudo gmc800-code“ oder im Display-Menü „Kopplungscode“.
# - Bluetooth mit Kopplung: ble-gmc verlangt LE Secure Connections mit Code vom Display
#   (Agent DisplayOnly); gmc800-kopplung zeigt bzw. löscht Kopplungen. BlueZ nur noch
#   Bluetooth LE (ControllerMode = le): klassisches Bluetooth braucht die Brücke nicht.
# - BlueZ nur als Peripheral: GATT-Client aus, MIDI-Plugin aus (sonst fragt der Pi bei jeder
#   Verbindung die Dienste des Mac/iPhones ab; das blockierte gelegentlich 30 s lang den
#   Verbindungsaufbau, „Verbunden“ ohne jede Anfrage bis zum Trennen)
# - automatische Sicherheitsupdates (unattended-upgrades, gmc800-updates --an), außer mit
#   „--ohne-updates“ oder wenn sie mit „sudo gmc800-updates --aus“ ausgeschaltet wurden
# - SSH nur mit Schlüssel: /etc/ssh/sshd_config.d/10-gmc800bridge.conf (PasswordAuthentication no),
#   nur wenn der aufrufende Benutzer einen Schlüssel in ~/.ssh/authorized_keys hat (sonst Warnung);
#   „--ssh-passwort“ lässt die Passwort-Anmeldung an, auch bei späteren Aufrufen
# - ser2net: kickolduser aus – ein zweiter WLAN-Client wird abgewiesen („Port already in use“),
#   statt den ersten mitten im Abruf hinauszuwerfen
# - Info-Text für Bluetooth und Display: /usr/local/share/gmc800bridge/info (Version aus ../VERSION)
# Mehrfach aufrufen schadet nicht (z. B. nach einer neuen Version). Ältere Installationen
# (Pfade „tickerling-pi“) werden dabei umgestellt.
set -euo pipefail
UPDATES=1
SSH_PASSWORT=0
for arg in "$@"; do
  case "$arg" in
    --ohne-updates) UPDATES=0 ;;
    --ssh-passwort) SSH_PASSWORT=1 ;;
    *) echo "Aufruf: sudo bash setup.sh [--ohne-updates] [--ssh-passwort]" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen." >&2; exit 1; }
cd "$(dirname "$0")"
for f in ble-gmc.py ble-gmc.service 99-gmc800.rules gmc800-code gmc800-kopplung gmc800-updates gmc800-tls.conf gmc800-tls.service; do
  [ -f "$f" ] || { echo "Fehlt im Ordner: $f" >&2; exit 1; }
done
python3 -c "import dbus, gi, serial" || { echo "Fehlt: python3-dbus, python3-gi oder python3-serial" >&2; exit 1; }
command -v ser2net >/dev/null || { echo "Fehlt: ser2net (apt install ser2net)" >&2; exit 1; }
if ! command -v stunnel4 >/dev/null && ! command -v stunnel >/dev/null; then
  echo "--- installiere stunnel4"
  apt-get install -y --no-install-recommends stunnel4
fi
STUNNEL=$(command -v stunnel4 || command -v stunnel)

# Eigener Benutzer für ble-gmc (Gruppe gmc800ble; dialout gibt der Dienst dazu)
id gmc800ble >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /nonexistent \
  --shell /usr/sbin/nologin gmc800ble
install -m 755 ble-gmc.py /usr/local/bin/ble-gmc
install -m 755 gmc800-kopplung /usr/local/bin/gmc800-kopplung
install -m 755 gmc800-updates /usr/local/bin/gmc800-updates
# Info-Text (Bluetooth-Merkmal 6E400005, Display „Info“). Das Format „tickerling-pi;stand=2;…“ bleibt
# wegen älterer App-Versionen: ältere Tickerling-Versionen lesen es und warnen bei einem Stand unter 2.
# Der Stand bleibt deshalb fest 2; die eigentliche Version steht in ../VERSION.
VERSION=$(tr -d '[:space:]' < ../VERSION 2>/dev/null || true)
DATUM=$(date -r ../VERSION +%Y-%m-%d 2>/dev/null || true)
install -d -m 755 /usr/local/share/gmc800bridge
printf 'tickerling-pi;stand=2;version=%s;datum=%s\n' "${VERSION:-unbekannt}" "$DATUM" > /usr/local/share/gmc800bridge/info
chmod 644 /usr/local/share/gmc800bridge/info
rm -rf /usr/local/share/tickerling-pi
install -m 644 99-gmc800.rules /etc/udev/rules.d/99-gmc800.rules
install -m 644 ble-gmc.service /etc/systemd/system/ble-gmc.service
udevadm control --reload
udevadm trigger --subsystem-match=tty
udevadm trigger --action=change --subsystem-match=leds

# ser2net: nur lokal erreichbar; von außen geht es nur über stunnel (TLS mit Kopplungscode).
SER2NET_CONF='%YAML 1.1
---
# gmc800bridge: nur lokal, davor stunnel an Port 3333 (gmc800-tls.service)
connection: &gmc800
    accepter: tcp,127.0.0.1,3334
    connector: serialdev,/dev/gmc800,115200n81,local
    options:
      kickolduser: false
'
if [ "$(cat /etc/ser2net.yaml 2>/dev/null)" != "${SER2NET_CONF%$'\n'}" ]; then
  if [ -f /etc/ser2net.yaml ] && [ ! -f /etc/ser2net.yaml.vor-gmc800 ]; then
    cp -p /etc/ser2net.yaml /etc/ser2net.yaml.vor-gmc800
  fi
  printf '%s' "$SER2NET_CONF" > /etc/ser2net.yaml
  systemctl enable ser2net
  systemctl restart ser2net
  echo "ser2net: nur noch 127.0.0.1:3334 (Sicherung: /etc/ser2net.yaml.vor-gmc800)"
fi

# stunnel mit Kopplungscode an Port 3333
id gmc800tls >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /nonexistent \
  --shell /usr/sbin/nologin gmc800tls
install -m 755 gmc800-code /usr/local/bin/gmc800-code
install -d -m 750 -o root -g gmc800tls /etc/gmc800-tls
install -m 644 gmc800-tls.conf /etc/gmc800-tls/stunnel.conf
sed "s#^ExecStart=.*#ExecStart=$STUNNEL /etc/gmc800-tls/stunnel.conf#" gmc800-tls.service \
  > /etc/systemd/system/gmc800-tls.service
chmod 644 /etc/systemd/system/gmc800-tls.service
/usr/local/bin/gmc800-code --anlegen
systemctl daemon-reload
systemctl enable gmc800-tls.service
systemctl restart gmc800-tls.service

# BlueZ: GATT-Client aus (gehört in [GATT], obwohl die Vorlage ihn unter [CSIS] aufführt)
bluez_changed=0
if ! grep -q '^Client *= *false' /etc/bluetooth/main.conf; then
  [ -f /etc/bluetooth/main.conf.vor-gmc800 ] || cp -p /etc/bluetooth/main.conf /etc/bluetooth/main.conf.vor-gmc800
  sed -i '/^\[GATT\]/a Client = false' /etc/bluetooth/main.conf
  bluez_changed=1
fi
# Nur Bluetooth LE: kein klassisches Bluetooth (SDP, Kopplung über BR/EDR) als Angriffsfläche
if ! grep -q '^ControllerMode *= *le' /etc/bluetooth/main.conf; then
  [ -f /etc/bluetooth/main.conf.vor-gmc800 ] || cp -p /etc/bluetooth/main.conf /etc/bluetooth/main.conf.vor-gmc800
  sed -i '/^ControllerMode *=/d; /^\[General\]/a ControllerMode = le' /etc/bluetooth/main.conf
  bluez_changed=1
fi
mkdir -p /etc/systemd/system/bluetooth.service.d
ovr=/etc/systemd/system/bluetooth.service.d/override.conf
if ! grep -q -- '--noplugin=midi' "$ovr" 2>/dev/null; then
  printf '[Service]\nExecStart=\nExecStart=/usr/libexec/bluetooth/bluetoothd --compat --noplugin=midi\n' > "$ovr"
  bluez_changed=1
fi
systemctl daemon-reload
if [ "$bluez_changed" = 1 ]; then
  systemctl restart bluetooth
  sleep 2
  echo "BlueZ: nur LE, GATT-Client und MIDI-Plugin aus (Sicherung: /etc/bluetooth/main.conf.vor-gmc800)"
fi

# Automatische Sicherheitsupdates: Standard an; ein früheres „aus“ bleibt
if [ "$UPDATES" = 0 ]; then
  /usr/local/bin/gmc800-updates --aus
elif [ "$(/usr/local/bin/gmc800-updates --status)" = aus ]; then
  echo "Automatische Updates: bleiben aus (einschalten: sudo gmc800-updates --an)"
else
  /usr/local/bin/gmc800-updates --an
fi

# SSH: Anmeldung nur mit Schlüssel. Bei sshd gilt die erste Angabe; 10-… kommt vor 50-cloud-init.conf,
# das der Raspberry Pi Imager je nach Auswahl mit „PasswordAuthentication yes“ anlegt.
SSHD_KONF=/etc/ssh/sshd_config.d/10-gmc800bridge.conf
# ältere Installationen: Datei umbenennen, die Wahl (--ssh-passwort) bleibt
[ -f /etc/ssh/sshd_config.d/10-tickerling-pi.conf ] && mv /etc/ssh/sshd_config.d/10-tickerling-pi.conf "$SSHD_KONF"
ssh_schreiben() {   # ssh_schreiben yes|no
  printf '# gmc800bridge (ble-gmc/setup.sh): SSH-Anmeldung %s\nPasswordAuthentication %s\nKbdInteractiveAuthentication no\n' \
    "$([ "$1" = no ] && echo "nur mit Schlüssel" || echo "auch mit Passwort (--ssh-passwort)")" "$1" > "$SSHD_KONF.neu"
  chmod 644 "$SSHD_KONF.neu"
  mv "$SSHD_KONF.neu" "$SSHD_KONF"
  if sshd -t 2>/dev/null; then
    systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || true
  else
    rm -f "$SSHD_KONF"; echo "SSH: Einstellung abgelehnt (sshd -t), nichts geändert" >&2
  fi
}
BENUTZER=${SUDO_USER:-root}
SCHLUESSEL="$(getent passwd "$BENUTZER" | cut -d: -f6)/.ssh/authorized_keys"
if [ -d /etc/ssh/sshd_config.d ] && command -v sshd >/dev/null; then
  if [ "$SSH_PASSWORT" = 1 ]; then
    ssh_schreiben yes
    echo "SSH: Passwort-Anmeldung bleibt an (--ssh-passwort, nicht empfohlen)"
  elif grep -q '^PasswordAuthentication yes' "$SSHD_KONF" 2>/dev/null; then
    echo "SSH: Passwort-Anmeldung bleibt an, wie mit --ssh-passwort gewählt (nur mit Schlüssel: sudo rm $SSHD_KONF, setup.sh erneut)"
  elif grep -qE '^(ssh-|ecdsa-|sk-)' "$SCHLUESSEL" 2>/dev/null; then
    ssh_schreiben no
    echo "SSH: nur noch mit Schlüssel"
  else
    echo "SSH: Warnung: $BENUTZER hat keinen SSH-Schlüssel ($SCHLUESSEL), Passwort-Anmeldung bleibt an." >&2
    echo "     Schlüssel einrichten (Anleitung, Abschnitt 4) und setup.sh erneut aufrufen." >&2
  fi
fi

systemctl disable ble-echo.service 2>/dev/null || true
systemctl enable ble-gmc.service
systemctl restart ble-gmc.service   # stoppt ble-echo (Conflicts=)
# wlan-menu legt sein Anzeige-Socket beim Start für die Gruppe gmc800ble an
systemctl try-restart wlan-menu.service 2>/dev/null || true
sleep 3

echo "--- Dienste"
for s in ble-gmc ble-echo bt-echo ser2net gmc800-tls; do printf '%-10s %s\n' "$s" "$(systemctl is-active $s || true)"; done
echo "--- ble-gmc"
journalctl -u ble-gmc -n 4 --no-pager -o cat
echo "--- GMC-800"
if [ -e /dev/gmc800 ]; then ls -l /dev/gmc800; else echo "/dev/gmc800 fehlt (GMC-800 nicht eingesteckt)"; fi
echo "--- Version: ${VERSION:-unbekannt}"
echo "--- Kopplungscode (Netzwerk, TLS-PSK): $(/usr/local/bin/gmc800-code)"
echo "--- Bluetooth: Beim ersten Verbinden fragt das Telefon nach einem Code; er steht dann auf dem Display."
echo "    Gekoppelte Geräte: $(/usr/local/bin/gmc800-kopplung --anzahl) (anzeigen: gmc800-kopplung, löschen: sudo gmc800-kopplung --loeschen)"
echo "--- $(/usr/local/bin/gmc800-updates | head -1)"
echo "Fertig."
