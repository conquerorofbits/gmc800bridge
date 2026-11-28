#!/bin/bash
# Beschleunigt den Start des Pi (gmc800bridge, Raspberry Pi Zero W).
# Aufruf auf dem Pi:
#   sudo bash speedup-boot.sh            # anwenden, danach „sudo reboot“
#   sudo bash speedup-boot.sh --zurueck  # letzte Sicherung zurückspielen, danach „sudo reboot“
#
# Befund 2026-11-09 (2:39 min bis multi-user.target):
# - NetworkManager schreibt beim Start seine Profile nach /etc/netplan/90-NM-*.yaml zurück.
#   Jedes Mal laufen „netplan generate“ und ein systemd daemon-reload (~17 s), viermal, also ~70 s,
#   bevor WLAN, wlan-menu und ser2net starten.
#   → Profile als gewöhnliche NM-Keyfiles nach /etc/NetworkManager/system-connections legen und
#     die YAML-Dateien entfernen. Name und UUID der Profile bleiben gleich.
# - cloud-init (Ersteinrichtung durch den Raspberry Pi Imager) läuft bei jedem Start, ~25 s.
#   → /etc/cloud/cloud-init.disabled
# - rpi-swap legt /var/swap bei jedem Start neu an (~20 s, 7 s CPU).
#   → Mechanism=zram (Swap im RAM, die Datei /var/swap entfernt rpi-swap selbst).
#
# Gesichert wird nach /var/backups/gmc800-boot/<Zeitpunkt>. Kommt das WLAN nach dem Neustart
# nicht hoch: am LCD „Hotspot an“, Mac mit dem Hotspot verbinden, „ssh <BENUTZER>@10.42.0.1“ und
# „sudo bash speedup-boot.sh --zurueck“.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen." >&2; exit 1; }

sicherung_basis=/var/backups/gmc800-boot
keyfile_dir=/etc/NetworkManager/system-connections
run_dir=/run/NetworkManager/system-connections
cloud_aus=/etc/cloud/cloud-init.disabled
swap_conf=/etc/rpi/swap.conf.d/90-gmc800.conf

zurueck() {
  local s
  s=$(ls -1d "$sicherung_basis"/*/ 2>/dev/null | tail -n 1)
  [ -n "$s" ] || { echo "Keine Sicherung in $sicherung_basis." >&2; exit 1; }
  s=${s%/}
  echo "Spiele Sicherung $s zurück"
  if [ -d "$s/netplan" ]; then
    cp -a "$s/netplan/." /etc/netplan/
    echo "  netplan: $(ls "$s/netplan" | tr '\n' ' ')"
  fi
  if [ -f "$s/angelegt.txt" ]; then
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      rm -f -- "$f"
      echo "  entfernt: $f"
    done < "$s/angelegt.txt"
  fi
  mv "$s" "$s.zurueckgespielt"
  echo "Fertig. Jetzt neu starten: sudo reboot"
}

if [ "${1:-}" = "--zurueck" ]; then
  zurueck
  exit 0
elif [ $# -gt 0 ]; then
  echo "Unbekannte Option: $1 (erlaubt: --zurueck)" >&2
  exit 1
fi

# --- Prüfen, bevor etwas geändert wird ---------------------------------------------------
declare -a yamls=() quellen=() ziele=()
shopt -s nullglob
for y in /etc/netplan/90-NM-*.yaml; do
  uuid=$(basename "$y" .yaml)
  uuid=${uuid#90-NM-}
  quelle=$(grep -l -x "uuid=$uuid" "$run_dir"/netplan-*.nmconnection 2>/dev/null | head -n 1 || true)
  [ -n "$quelle" ] || { echo "Kein NM-Profil mit UUID $uuid in $run_dir gefunden (zu $y). Abbruch." >&2; exit 1; }
  id=$(sed -n 's/^id=//p' "$quelle" | head -n 1)
  name=${id#netplan-}
  name=${name//\//_}
  ziel="$keyfile_dir/$name.nmconnection"
  [ ! -e "$ziel" ] || { echo "$ziel gibt es schon. Abbruch." >&2; exit 1; }
  yamls+=("$y"); quellen+=("$quelle"); ziele+=("$ziel")
done
shopt -u nullglob

cloud_noetig=0; swap_noetig=0
[ ! -e "$cloud_aus" ] && [ -d /etc/cloud ] && cloud_noetig=1
[ ! -e "$swap_conf" ] && [ -d /etc/rpi ] && swap_noetig=1
if [ ${#yamls[@]} -eq 0 ] && [ $cloud_noetig -eq 0 ] && [ $swap_noetig -eq 0 ]; then
  echo "Nichts zu tun, alles schon umgestellt."
  exit 0
fi

# Eigene Sicherung je Lauf (nie eine vorhandene überschreiben)
mkdir -p "$sicherung_basis"
sicherung="$sicherung_basis/$(date +%Y%m%d-%H%M%S)"
n=1
while ! mkdir "$sicherung" 2>/dev/null; do
  sicherung="$sicherung_basis/$(date +%Y%m%d-%H%M%S)-$n"; n=$((n + 1))
done
: > "$sicherung/angelegt.txt"
echo "Sicherung: $sicherung"

# --- 1. NetworkManager ohne netplan -------------------------------------------------------
if [ ${#yamls[@]} -eq 0 ]; then
  echo "NetworkManager: keine /etc/netplan/90-NM-*.yaml, nichts zu tun"
else
  mkdir -p "$sicherung/netplan" "$keyfile_dir"
  for i in "${!yamls[@]}"; do
    install -m 600 -o root -g root "${quellen[$i]}" "${ziele[$i]}"
    echo "${ziele[$i]}" >> "$sicherung/angelegt.txt"
    mv "${yamls[$i]}" "$sicherung/netplan/"
    echo "NetworkManager: $(basename "${yamls[$i]}") → ${ziele[$i]}"
  done
fi

# --- 2. cloud-init abschalten ------------------------------------------------------------
if [ -e "$cloud_aus" ]; then
  echo "cloud-init: schon abgeschaltet"
elif [ -d /etc/cloud ]; then
  touch "$cloud_aus"
  echo "$cloud_aus" >> "$sicherung/angelegt.txt"
  echo "cloud-init: abgeschaltet ($cloud_aus)"
fi

# --- 3. Swap im RAM statt Datei -----------------------------------------------------------
if [ -e "$swap_conf" ]; then
  echo "Swap: $swap_conf gibt es schon"
elif [ -d /etc/rpi ]; then
  mkdir -p "$(dirname "$swap_conf")"
  printf '# speedup-boot.sh: kein Neuanlegen von /var/swap bei jedem Start\n[Main]\nMechanism=zram\n' > "$swap_conf"
  echo "$swap_conf" >> "$sicherung/angelegt.txt"
  echo "Swap: zram ($swap_conf)"
fi

echo
echo "Fertig. Jetzt neu starten: sudo reboot"
echo "Danach prüfen: systemd-analyze; systemd-analyze critical-chain; nmcli -f NAME,FILENAME con show"
