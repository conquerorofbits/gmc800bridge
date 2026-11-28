#!/bin/bash
# Richtet auf dem Pi "gmc800bridge" die WLAN-Auswahl (LCD parallel + 3 Tasten) ein.
# Aufruf auf dem Pi, im Ordner mit den Dateien: sudo bash setup.sh
#
# - /usr/local/bin/wlan-menu + wlan-menu.service (startet sofort und bei jedem Boot)
# - /usr/local/bin/gmc800-hotspot + gmc800-hotspot.service (eigenes WLAN, nur über das Menü)
# - /usr/local/bin/lcd-text + lcd-boot/-poweroff/-reboot.service (LCD-Meldungen beim Start und
#   beim Herunterfahren, wenn wlan-menu nicht läuft)
# - /etc/gmc800-hotspot/hostapd.conf (einmal angelegt: SSID = Hostname, Zufallspasswort)
# Keine Änderung an config.txt nötig: LCD und Tasten sind gewöhnliche GPIOs.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen." >&2; exit 1; }
cd "$(dirname "$0")"
for f in wlan-menu.py wlan-menu.service gmc800-hotspot gmc800-hotspot.service lcd-text.c lcd-boot.service lcd-poweroff.service lcd-reboot.service; do
  [ -f "$f" ] || { echo "Fehlt im Ordner: $f" >&2; exit 1; }
done
python3 -c "import gpiod; from gpiod.line import Edge" || { echo "Fehlt: python3-libgpiod (v2)" >&2; exit 1; }
command -v nmcli >/dev/null || { echo "nmcli fehlt (NetworkManager)" >&2; exit 1; }
[ -x /usr/sbin/dnsmasq ] || { echo "dnsmasq fehlt: apt install dnsmasq-base" >&2; exit 1; }
if [ ! -x /usr/sbin/hostapd ]; then
  echo "--- installiere hostapd"
  apt-get install -y --no-install-recommends hostapd
fi
# Der mitgelieferte hostapd-Dienst bleibt aus; gestartet wird nur über gmc800-hotspot.
systemctl disable --now hostapd.service 2>/dev/null || true
systemctl mask hostapd.service 2>/dev/null || true

CONF=/etc/gmc800-hotspot/hostapd.conf
if [ ! -f "$CONF" ]; then
  install -d -m 700 /etc/gmc800-hotspot
  PSK=$(LC_ALL=C tr -dc 'abcdefghjkmnpqrstuvwxyz23456789' </dev/urandom | head -c 10 || true)
  umask 077
  cat >"$CONF" <<EOF
# Eigenes WLAN von gmc800bridge (gmc800-hotspot.service). Nach Änderungen im Menü
# Hotspot aus- und wieder einschalten.
interface=wlan0
driver=nl80211
ssid=$(hostname -s)
country_code=DE
hw_mode=g
channel=6
ieee80211n=1
wmm_enabled=1
auth_algs=1
ignore_broadcast_ssid=0
# nur WPA2-PSK mit CCMP; kein WPA-PSK-SHA256/PMF (BCM43430 und Apple-Geräte)
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_passphrase=$PSK
ctrl_interface=/run/hostapd
EOF
  echo "--- $CONF angelegt (SSID $(hostname -s))"
fi
# Profil aus dem ersten Versuch mit NetworkManager-Hotspot entfernen
nmcli -t -f NAME con show | grep -qx gmc800bridge-hotspot && nmcli con delete id gmc800bridge-hotspot

install -m 755 wlan-menu.py /usr/local/bin/wlan-menu
install -m 755 gmc800-hotspot /usr/local/bin/gmc800-hotspot
install -m 644 wlan-menu.service /etc/systemd/system/wlan-menu.service
install -m 644 gmc800-hotspot.service /etc/systemd/system/gmc800-hotspot.service
# LCD-Meldungen beim Start und Herunterfahren: kleines C-Programm, auf dem Pi übersetzt
# (gcc + linux/gpio.h genügen)
LCD_UNITS="lcd-boot.service lcd-poweroff.service lcd-reboot.service"
if command -v gcc >/dev/null && [ -f /usr/include/linux/gpio.h ]; then
  gcc -O2 -Wall -o /usr/local/bin/lcd-text lcd-text.c
  rm -f /usr/local/bin/lcd-boot                    # alter Name bis 9.11.2026
  for u in $LCD_UNITS; do install -m 644 "$u" "/etc/systemd/system/$u"; done
  LCD_TEXT=1
else
  echo "--- gcc oder linux/gpio.h fehlt (apt install gcc linux-libc-dev): keine Start-/Abschaltmeldung"
  LCD_TEXT=0
fi
systemctl daemon-reload
if [ "$LCD_TEXT" = 1 ]; then
  # reenable: WantedBy hat sich geändert bzw. ist neu
  for u in $LCD_UNITS; do systemctl reenable "$u"; done
fi
systemctl enable wlan-menu.service
systemctl restart wlan-menu.service
sleep 3

echo "--- wlan-menu: $(systemctl is-active wlan-menu || true)"
journalctl -u wlan-menu -n 6 --no-pager -o cat
echo "Fertig."
