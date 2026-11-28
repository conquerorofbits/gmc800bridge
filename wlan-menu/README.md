# WLAN-Auswahl am Pi „gmc800bridge“ (LCD + 3 Tasten)

Ein 2-zeiliges LCD zeigt das verbundene WLAN und die IP-Adresse; mit den Tasten **auf**,
**ab** und **Eingabe** lässt sich ein anderes Netz wählen, auch mit Passworteingabe. Der Dienst
`wlan-menu` steuert NetworkManager über `nmcli`.

Stand 8.11.2026: auf dem Pi als Dienst eingerichtet; Display, alle drei Tasten und die
Netzliste mit echtem NetworkManager geprüft. Ein Wechsel in ein anderes Netz (mit
Passworteingabe) ist am Gerät noch nicht ausprobiert.

## Hardware

LCD-Modul 16×2 mit HD44780 ohne I2C (wie im ELEGOO-Starterkit), parallel im 4-Bit-Modus.
Der Zeichensatz-ROM ist egal (A00, A02, kyrillisch): Umlaute, ß und ° laden `wlan-menu` und
`lcd-text` beim Start als eigene Zeichen ins CGRAM.
Belegung wie im Dienst eingestellt (`--lcd-pins RS,E,D4,D5,D6,D7`, `--keys auf,ab,Eingabe`):

| LCD-Pin | Signal | Pi (BCM / Stiftleiste) |
|---|---|---|
| 1 | VSS | GND / Pin 6 |
| 2 | VDD | 5 V / Pin 2 |
| 3 | V0 | Schleifer des 10-kΩ-Potis; Enden an 5 V und GND |
| 4 | RS | GPIO25 / Pin 22 |
| 5 | RW | GND (Pin 14) – **muss** an GND liegen |
| 6 | E | GPIO24 / Pin 18 |
| 7–10 | D0–D3 | frei lassen |
| 11 | D4 | GPIO23 / Pin 16 |
| 12 | D5 | GPIO22 / Pin 15 |
| 13 | D6 | GPIO27 / Pin 13 |
| 14 | D7 | GPIO18 / Pin 12 |
| 15 | A (Licht +) | 5 V / Pin 4 über 220 Ω |
| 16 | K (Licht −) | GND / Pin 20 |

| Taste | Pi (BCM / Stiftleiste) |
|---|---|
| auf | GPIO5 / Pin 29 → GND (Pin 30) |
| ab | GPIO6 / Pin 31 → GND (Pin 30) |
| Eingabe | GPIO13 / Pin 33 → GND (Pin 34) |

- Das LCD läuft mit 5 V, die Pi-Pins liefern 3,3 V; das reicht dem HD44780 als High-Pegel
  (≥ 2,2 V). Weil RW an GND liegt, sendet das LCD nie zurück, die Pi-Pins sehen also keine 5 V.
- Kontrast mit dem Poti einstellen: ohne passende Spannung an V0 sieht man nichts oder nur Balken.
- Die Taster brauchen keine Widerstände, die internen Pull-ups sind an.
- Schon belegt und deshalb ausgespart: GPIO3 (Abschaltknopf, `gpio-shutdown`) und GPIO17
  (WLAN-LED, `gpio-led`). An `config.txt` ändert sich nichts.
- Das Hintergrundlicht ist so dauernd an. Soll es im Bildschirmschoner ausgehen, A über einen
  Transistor schalten (z. B. BC547: Basis über 1 kΩ an GPIO12 / Pin 32, Emitter GND, Kollektor
  an K) und im Dienst `--light-pin 12` ergänzen.

## Bedienung

| Anzeige | auf / ab | Eingabe | Eingabe lang (≥ 1,2 s) |
|---|---|---|---|
| Status (WLAN-Name, IP) | – | Menü | Menü |
| Menü (Hotspot, Kopplungscode, Bluetooth, WLAN-LED, WLAN, Info, Zurück) | blättern | wählen | zurück zum Status |
| Info (Version und Datum) | zurück ins Menü | zurück ins Menü | zurück ins Menü |
| Kopplungscode | – | zurück ins Menü | „Neuer Code?“ (gmc800-code --neu) |
| Bluetooth | – | „Alle entkoppeln?“ (gmc800-kopplung --loeschen) | zurück ins Menü |
| Bluetooth-Code (beim Koppeln) | ausblenden | ausblenden | ausblenden |
| WLAN (Netzliste) | blättern | verbinden | zurück ins Menü |
| Passwort | Zeichen wählen (halten = schnell) | Zeichen übernehmen | fertig |
| Ja/Nein-Frage | umschalten | wählen | Nein |

- **Bluetooth-Code:** Koppelt sich ein Gerät über Bluetooth, schickt `ble-gmc` den sechsstelligen
  Code als Datagramm an `/run/wlan-menu/anzeige.sock` (Ordner nur für root). Er erscheint über
  jedem Bildschirm, auch dem Schoner, bis die Kopplung endet, eine Taste gedrückt wird oder 40 s
  vergehen. `--display-socket ""` schaltet das ab.
- Menü: „Hotspot an“ bzw. „Hotspot aus“, „Kopplungscode“, „Bluetooth“, „WLAN-LED zeigt“, „WLAN“, „Info“ und „Zurück“.
  „Info“ zeigt Version und Datum aus `/usr/local/share/gmc800bridge/info`; jede Taste führt zurück.
  „Bluetooth“ zeigt die Zahl der gekoppelten Geräte; Eingabe löscht nach Rückfrage alle.
  „Kopplungscode“ zeigt den Code für die verschlüsselte Netzwerkverbindung aus
  `/etc/gmc800-tls/psk` (angelegt von `ble-gmc/setup.sh`) als `Code ABCD-EFGH` / `JKMN-PQRS`;
  lange Eingabe erzeugt nach Rückfrage einen neuen (alte Kopplungen werden ungültig). „WLAN“ sucht
  und öffnet die Netzliste.
- Netzliste nach Signalstärke: `*` = verbunden, `+` = gespeichert, `gesch.` = Passwort nötig.
  Lange Namen laufen durch. Am Ende stehen „Neu suchen“ und „Zurück“ (ins Menü). Nach einer
  erfolgreichen Verbindung erscheint wieder die Statusanzeige.
- **WLAN-LED** (GPIO17, Kernel-Trigger `netdev`): „WLAN-LED zeigt“ schaltet mit Eingabe
  zwischen „alle Pakete“ und „nur gesendete“ um. Mit „alle Pakete“ blinkt die LED auch ohne
  Datenabruf fast dauernd, weil der Pi ständig Rundsendungen anderer Geräte empfängt (vor
  allem mDNS/Bonjour, gemessen ≈ 6 Pakete/s). Mit „nur gesendete“ blinkt sie nur, wenn der Pi
  selbst sendet, z. B. bei einer Abfrage über ser2net. Die Wahl steht in
  `/var/lib/wlan-menu/led` und gilt nach einem Neustart wieder, sobald `wlan-menu` läuft (bis
  dahin blinkt die LED bei allen Paketen). Während eines Bluetooth-Abrufs leiht sich
  `ble-gmc` die LED und lässt sie bei BLE-Verkehr blinken (siehe `ble-gmc/README.md`); eine
  in dieser Zeit getroffene Wahl gilt danach. Andere LED: `--led NAME`, `--led ""` blendet den
  Eintrag aus.
- Gespeicherte und offene Netze verbinden ohne Passwort. Scheitert ein gespeichertes Netz,
  fragt das Menü „Passwort neu?“.
- Passwort: Die Zeichenliste beginnt bei `a`, danach kommen A–Z, 0–9 und die Sonderzeichen;
  vor dem `a` liegen `<Löschen>` und `<Fertig>`, ganz am Ende `<Abbruch>`. Das zuletzt
  gewählte Zeichen bleibt stehen. Mindestens 8 Zeichen (WPA).
  Auf dem LCD erscheint `\` als ¥ und `~` als →; das Passwort selbst stimmt trotzdem.
- **Bildschirmschoner:** Nach 2 Minuten ohne Taste verlässt das Menü jedes Untermenü, auch
  eine angefangene Passworteingabe oder eine Ja/Nein-Frage, und kehrt ganz nach oben zurück.
  Dann wandert die IP-Adresse (ohne WLAN „Kein WLAN“) alle 5 s an eine zufällige Stelle.
  Mit `--light-pin` geht zusätzlich die Beleuchtung aus. Der nächste Tastendruck beendet den
  Schoner, zeigt den Status und löst sonst nichts aus. Die Wartezeit lässt sich mit
  `--saver SEKUNDEN` ändern.
- Scheitert ein neues Netz, entfernt der Dienst das dabei angelegte Profil wieder. NetworkManager
  verbindet sich dann von selbst wieder mit einem gespeicherten Netz.
- Achtung: Ein Wechsel auf ein anderes Netz trennt SSH und ser2net im bisherigen Netz.
- **Start und Ende:** Gleich nach dem Einschalten schreibt `lcd-boot.service` „gmc800bridge /
  startet ...“ aufs LCD; das Menü übernimmt nach etwa einer Minute (es wartet auf
  NetworkManager). Beim Herunterfahren endet `wlan-menu` und löscht das LCD, danach schreibt
  `lcd-poweroff.service` „Heruntergefahren / Strom trennen“ bzw. beim Neustart
  `lcd-reboot.service` „Neustart ...“. Wird nur der Dienst gestoppt, bleibt das LCD leer. Das
  Hintergrundlicht hängt ohne `--light-pin` fest an 5 V und bleibt an, solange Strom anliegt.

## Hotspot (eigenes WLAN)

Wo kein bekanntes WLAN erreichbar ist, spannt der Pi sein eigenes Netz auf: Menü →
„Hotspot an“. Das LCD zeigt danach Name und Passwort (8 s), die Statusanzeige `AP <Name>` und
`10.42.0.1`. iPhone, iPad oder Mac verbinden sich mit diesem WLAN; die App erreicht den Pi dann
unter `10.42.0.1` (oder `gmc800bridge.local`), stunnel weiter auf Port 3333 (mit Kopplungscode).

- Technisch ist das kein IBSS-„Ad-hoc“-Netz, sondern ein Access Point mit WPA2-PSK (CCMP,
  2,4 GHz, Kanal 6). Echten Ad-hoc-Netzen kann iOS nicht beitreten.
- Der Dienst `gmc800-hotspot` nimmt NetworkManager `wlan0` ab (`nmcli dev set wlan0 managed
  no`, nur bis zum nächsten Neustart), startet `hostapd` und `dnsmasq` (DHCP 10.42.0.10–254,
  ohne Gateway und DNS, damit Telefone fürs Internet ihr Mobilnetz behalten) und gibt `wlan0`
  beim Beenden zurück. NetworkManager verbindet dann von selbst wieder ein gespeichertes Netz.
- **Warum nicht der Hotspot von NetworkManager:** Getestet am 9.11.2026: NetworkManager bietet
  im AP-Modus immer zusätzlich `WPA-PSK-SHA256` an. Mit PMF startet der BCM43430 des Zero W
  den AP gar nicht (`set_key failed … Invalid argument`), ohne PMF startet er, aber weder Mac
  noch iPhone treten bei. Ein offener NetworkManager-Hotspot funktionierte.
- Name und Passwort stehen in `/etc/gmc800-hotspot/hostapd.conf` (`ssid=`, `wpa_passphrase=`,
  nur für root lesbar). `setup.sh` legt die Datei einmal an: Name = Hostname, Passwort zufällig
  (10 Zeichen ohne verwechselbare wie l/1, o/0). Im Menü steht das Passwort unter
  „Hotspot aus“. Änderungen gelten beim nächsten Einschalten.
- Der Funkchip des Zero W kann nicht gleichzeitig Client und Access Point sein: Mit dem
  Hotspot endet die bisherige WLAN-Verbindung (SSH, ser2net im Heimnetz), und die Netzliste
  ist leer. Ein anderes Netz erst nach „Hotspot aus“ wählen.
- Nach einem Neustart ist der Hotspot aus.
- Am Gerät geprüft (9.11.2026): Mac, iPhone und Apple Watch verbunden (WPA2, DHCP);
  „Hotspot aus“ kehrt nach ~7 s ins gespeicherte WLAN zurück. Die iOS-App erreicht ser2net
  über `10.42.0.1:3333`; mit angeschlossenem GMC-800 noch nicht ausprobiert.

## Dateien

| Datei | Zweck |
|---|---|
| `wlan-menu.py` | Dienst: LCD-Treiber und Tasten (libgpiod, Flanken-Ereignisse), Menü, nmcli |
| `wlan-menu.service` | systemd-Dienst; GPIOs für LCD und Tasten in `ExecStart` |
| `lcd-text.c` | schreibt zwei Zeilen aufs LCD, C ohne Bibliotheken (GPIO-uAPI v2); `setup.sh` übersetzt es auf dem Pi |
| `lcd-boot.service` | Startmeldung: ohne Abhängigkeiten früh im Boot, vor `wlan-menu` |
| `lcd-poweroff.service`, `lcd-reboot.service` | Meldung beim Ausschalten bzw. Neustart, nach dem Ende von `wlan-menu` |
| `gmc800-hotspot` | Hotspot ein (`run`: hostapd + dnsmasq) und aus (`cleanup`) |
| `gmc800-hotspot.service` | systemd-Dienst dazu, startet nicht beim Booten |
| `setup.sh` | installiert hostapd und beide Dienste, legt die Hotspot-Konfiguration an |

## Einrichten (wenn die Hardware dran ist)

Auf dem Pi (siehe Abschnitt 6.6 der [Anleitung](../README.md)):

```bash
sudo bash ~/gmc800bridge/wlan-menu/setup.sh
systemctl is-active wlan-menu; journalctl -u wlan-menu -n 20 --no-pager -o cat
```

Andere Pins: in `/etc/systemd/system/wlan-menu.service` die Werte von `--lcd-pins` bzw.
`--keys` ändern, dann `sudo systemctl daemon-reload && sudo systemctl restart wlan-menu`.
Zeigt das LCD nur Balken in der oberen Zeile, kam die Initialisierung nicht an: RS, E und
D4–D7 prüfen; sind beide Zeilen leer, den Kontrast drehen.

## Probelauf ohne Hardware

Auf dem Mac oder dem Pi, Anzeige und Tasten im Terminal, NetworkManager als Attrappe
(richtiges Passwort der Attrappe: `aaaaaaab`):

```bash
python3 wlan-menu/wlan-menu.py --sim --fake-nm
```

Tasten: `w`/`s` = auf/ab, Eingabe oder `e` = Eingabe, `l` = Eingabe lang, `q` = Ende.
Der Hotspot der Attrappe hat das Passwort `k7mx3pqa9e`.
Ohne `--fake-nm` (nur auf dem Pi) arbeitet die Attrappe mit dem echten NetworkManager.
