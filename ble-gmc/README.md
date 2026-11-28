# ble-gmc: Bluetooth-LE- und WLAN-Zugang zum GMC-800

Der Pi stellt die serielle Schnittstelle des GMC-800 bereit:

```
App ──BLE/NUS (gekoppelt)──  ble-gmc  ─────────────────────────┐
App ──TCP 3333, TLS-PSK──  stunnel ──  ser2net (127.0.0.1:3334) ┴─ /dev/gmc800 ──USB── GMC-800
```

Einrichten: `sudo bash setup.sh` (siehe Abschnitt 6.5 der [Anleitung](../README.md)).

## Dateien

| Datei | Zweck |
|---|---|
| `ble-gmc.py` | Brücke NUS ↔ USB-Seriell; öffnet das Gerät beim ersten Schreiben, gibt es bei „Notify aus“, beim Trennen oder nach 15 s ohne Schreiben frei. Antworten in Stücken von MTU − 3 Bytes. |
| `ble-gmc.service` | systemd-Dienst als Benutzer `gmc800ble` (Gruppe `dialout`, ohne Capabilities, Dateisystem schreibgeschützt). |
| `99-gmc800.rules` | udev: `/dev/gmc800` für CH340 (1A86:7523, `ttyUSB*`) und STM32 (0483:5740, `ttyACM*`); WLAN-LED für die Gruppe `gmc800ble` beschreibbar. |
| `setup.sh` | Installiert alles, schreibt `/etc/ser2net.yaml` (nur `127.0.0.1:3334`; Sicherung `/etc/ser2net.yaml.vor-gmc800`), richtet stunnel mit Kopplungscode, BlueZ (nur LE), automatische Updates und SSH nur mit Schlüssel ein. Mehrfach aufrufbar. |
| `gmc800-tls.conf`, `gmc800-tls.service` | stunnel an Port 3333: TLS 1.2 mit PSK (`/etc/gmc800-tls/psk`), läuft als `gmc800tls`. |
| `gmc800-code` | Kopplungscode zeigen (`sudo gmc800-code`), anlegen (`--anlegen`) oder neu erzeugen (`--neu`). |
| `gmc800-kopplung` | Bluetooth-Kopplungen zeigen (`gmc800-kopplung`, `--anzahl`) oder löschen (`sudo gmc800-kopplung --loeschen`). |
| `gmc800-updates` | Automatische Updates (unattended-upgrades) zeigen, ein- (`--an`) oder ausschalten (`--aus`). Nimmt die Korrekturen aus Raspbian und dem Raspberry-Pi-Archiv, behält geänderte Konfigurationsdateien, startet nicht selbst neu. |
| `gmc-sim.py` | Attrappe eines GMC-800 an einem Pseudo-Terminal (Probelauf ohne Gerät). |

## Bluetooth-Merkmale

Nordic UART Service `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`; die anderen UUIDs haben dieselbe Endung.

| UUID | Name | Inhalt |
|---|---|---|
| `6E400002-…` | RX (write, write-without-response) | Bytes an den GMC-800 |
| `6E400003-…` | TX (notify) | Antworten des GMC-800 |
| `6E400004-…` | Anmeldung (read) | meldet den Client als Besitzer an: `OK` oder `BELEGT: <Grund>` |
| `6E400005-…` | Info (read) | Inhalt von `/usr/local/share/gmc800bridge/info`, z. B. `tickerling-pi;stand=2;version=1.0.0;datum=2026-11-28` |

Der Info-Text behält das Format `tickerling-pi;stand=2;…` mit festem Stand 2: Ältere Versionen der
App Tickerling (bis 2.2.x) werten es aus und würden sonst vor einer veralteten Brücke warnen.

## Kopplung

Alle Merkmale tragen die BlueZ-Flags `secure-read`, `secure-write` bzw. `secure-notify`: Zugriff nur
über eine verschlüsselte, authentifizierte Verbindung mit LE Secure Connections. `ble-gmc` meldet sich
bei BlueZ als Agent mit der Fähigkeit *DisplayOnly*. Ein Telefon oder Mac koppelt damit per
*Passkey Entry*: BlueZ würfelt einen sechsstelligen Code, `ble-gmc` schickt ihn an
`/run/wlan-menu/anzeige.sock`, das Display zeigt ihn, und im Dialog des Systems wird er eingetippt.
Kopplungen ohne Code (Just Works) lehnt die Brücke ab. Der Code steht außerdem im Journal
(`journalctl -u ble-gmc -f`, für Brücken ohne Display).

| Fall | Verhalten (iPhone und Mac) |
|---|---|
| erstes Verbinden | System fragt nach dem Code, Display zeigt ihn |
| Dialog abgebrochen | keine Kopplung, kein Zugriff |
| am Pi entkoppelt, Gerät kennt die alte Kopplung noch | macOS: Fehler nach rund 3 s, Gerät in den Einstellungen entfernen. iOS: koppelt neu mit Dialog |
| Gerät am Mac entfernt | macOS findet die Brücke erst nach Bluetooth aus/ein wieder |

`--ohne-kopplung` schaltet die Kopplung ab (nur für Tests). `setup.sh` setzt `ControllerMode = le` in
`/etc/bluetooth/main.conf` und schaltet in BlueZ den GATT-Client und das MIDI-Plugin ab; sonst hing
der Verbindungsaufbau gelegentlich 30 s.

## Nur ein Client zur Zeit

Lesen zwei Clients gleichzeitig, vermischen sich die Antworten des GMC-800. Darum gilt:

| Fall | Verhalten |
|---|---|
| WLAN + WLAN | ser2net mit `kickolduser: false`: der zweite bekommt `Port already in use` und wird getrennt |
| WLAN + Bluetooth | ser2net und `ble-gmc` öffnen `/dev/gmc800` exklusiv; wer zu spät kommt, wird abgewiesen (ser2net: `Device open failure: …`, `ble-gmc`: `BELEGT`) |
| Bluetooth + Bluetooth | `ble-gmc` bedient nur einen Besitzer; fremde Schreibzugriffe werden mit `org.bluez.Error.NotPermitted` abgelehnt. Frei bei „Notify aus“, Trennen oder 15 s ohne Schreiben |

Warum Anmeldung per Lesen: Notify geht an alle verbundenen Geräte, ein Zwangstrennen wirkt bei
iOS nicht, und Fehler auf Schreibzugriffe meldet macOS nicht verlässlich.

## WLAN-LED zeigt auch Bluetooth-Abrufe

Die LED an GPIO17 (`wlan`, sonst Kernel-Trigger `netdev` auf `wlan0`) blinkt auch, wenn Daten über
Bluetooth fließen. Solange ein Bluetooth-Gerät Besitzer ist, leiht sich `ble-gmc` die LED (Trigger
`oneshot`, invertiert) und lässt sie bei jedem Paket kurz ausgehen; danach bekommt `netdev` sie mit
der Wahl aus dem wlan-menu zurück. `--led ""` schaltet das ab.

## Wenn etwas nicht klappt

| Zeichen | Prüfen |
|---|---|
| `/dev/gmc800` fehlt | `lsusb` (Gerät sichtbar?), `journalctl -k -n 20` (Treiber `ch341`/`cdc_acm`?), anderer OTG-Adapter/Kabel |
| `GMC-800 nicht verfügbar` im Log | `journalctl -u ble-gmc -n 20`; läuft gerade eine WLAN-Verbindung über ser2net? |
| App findet kein Gerät | `systemctl is-active ble-gmc`; im Log „Werbung aktiv (…, NUS)“? |
| langsam | Antwortzeiten schwanken (60–600 ms); WLAN und Bluetooth teilen sich beim Pi Zero W den Funkchip |
| mehr Protokoll | `--verbose` in `ble-gmc.service` ergänzen, `sudo systemctl daemon-reload && sudo systemctl restart ble-gmc` |

## Probelauf ohne Gerät (Attrappe)

Der Dienst spricht nur mit `/dev/gmc800`. Für die Attrappe auf einem **Test-Pi** ein Drop-in anlegen
(nicht auf einer Brücke im Einsatz: jeder Prozess des Benutzers könnte sonst über `~/gmc-sim` einen
falschen Zähler unterschieben). Das Drop-in lässt `ble-gmc` als root laufen, weil der Dienstbenutzer
das Pseudo-Terminal der Attrappe nicht öffnen darf. Auf dem Pi, `<BENUTZER>` ersetzen; `speicher.bin`
sind Rohdaten eines Verlaufsspeichers:

```bash
sudo mkdir -p /etc/systemd/system/ble-gmc.service.d
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 /usr/local/bin/ble-gmc --device /dev/gmc800 --device /home/<BENUTZER>/gmc-sim\nUser=root\nGroup=root\nProtectHome=no\n' | sudo tee /etc/systemd/system/ble-gmc.service.d/attrappe.conf
sudo systemctl daemon-reload && sudo systemctl restart ble-gmc
cd ~/gmc800bridge/ble-gmc && setsid -f python3 gmc-sim.py --flash speicher.bin > sim.log 2>&1 < /dev/null
```

Attrappe beenden: `pkill -f "python3 gmc-sim"`. Drop-in entfernen: `sudo rm -r
/etc/systemd/system/ble-gmc.service.d`, dann `sudo systemctl daemon-reload` und
`sudo systemctl restart ble-gmc`.
