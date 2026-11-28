#!/bin/bash
# Benennt den Pi um (Standard: "geiger" -> "gmc800bridge").
# Aufruf auf dem Pi: sudo bash rename-pi.sh [neuer Name] [alter Name]
#
# - Hostname (hostnamectl) und Eintrag 127.0.1.1 in /etc/hosts
# - mDNS-Name <neu>.local (avahi-daemon neu starten)
# - Bluetooth-Name des Adapters
# - BLE-Werbename in /usr/local/bin/ble-gmc und /usr/local/bin/ble-echo, Dienste neu starten
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen." >&2; exit 1; }
neu="${1:-gmc800bridge}"
alt="${2:-geiger}"
[[ "$neu" =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]] || { echo "Ungültiger Hostname: $neu" >&2; exit 1; }

hostnamectl set-hostname "$neu"
if grep -qE '^127\.0\.1\.1[[:space:]]' /etc/hosts; then
  sed -i -E "s/^127\.0\.1\.1[[:space:]].*/127.0.1.1\t$neu/" /etc/hosts
else
  printf '127.0.1.1\t%s\n' "$neu" >> /etc/hosts
fi
systemctl restart avahi-daemon 2>/dev/null || true

for f in /usr/local/bin/ble-gmc /usr/local/bin/ble-echo; do
  [ -f "$f" ] || continue
  sed -i "s/\b$alt\b/$neu/g" "$f"
  echo "angepasst: $f"
done

systemctl restart bluetooth
sleep 2
bluetoothctl system-alias "$neu" >/dev/null 2>&1 || true
for s in ble-gmc ble-echo; do
  if systemctl is-enabled --quiet "$s" 2>/dev/null; then systemctl restart "$s"; fi
done
sleep 3

echo "--- Hostname: $(hostname)"
grep -E '^127\.0\.1\.1' /etc/hosts
bluetoothctl show | grep -E 'Name|Alias' || true
for s in ble-gmc ble-echo ser2net avahi-daemon; do printf '%-13s %s\n' "$s" "$(systemctl is-active $s || true)"; done
echo "Fertig. Im Netz jetzt als $neu.local erreichbar."
