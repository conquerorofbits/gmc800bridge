# gmc800bridge – WLAN- und Bluetooth-Brücke für den GQ GMC-800

> **Privates Bastelprojekt, ohne Gewähr.** gmc800bridge ist kein Produkt. Es gibt keinen Support,
> keine Zusage zu Updates oder Sicherheitskorrekturen und keine Garantie, dass es funktioniert oder
> sicher ist. Du baust und betreibst die Brücke auf eigenes Risiko. Lizenz: [MIT](LICENSE).
> Sicherheitslücken bitte wie in [SECURITY.md](SECURITY.md) beschrieben melden.

Mit dieser Anleitung baust du einen kleinen Server, über den eine App deinen
**GQ GMC-800** ohne Kabel ausliest: Ein Raspberry Pi Zero W steckt per USB am Zähler und
stellt ihn über **WLAN** und **Bluetooth LE** bereit. Ein kleines Display mit drei Tasten
zeigt die IP-Adresse, wechselt das WLAN und schaltet unterwegs einen eigenen Hotspot ein.

```
iPhone / iPad / Mac ──WLAN──────────┐
      (App)                         ├── Raspberry Pi Zero W ──USB── GMC-800
iPhone / iPad / Mac ──Bluetooth LE──┘        │
                                             └─ LCD 16×2, 3 Tasten, Aus-Knopf, WLAN-LED
```

Was du brauchst:

- einen GQ GMC-800,
- eine App, die die Schnittstelle der Brücke spricht (Abschnitt 11), z. B. Tickerling für
  iPhone/iPad oder Mac,
- die Teile aus Abschnitt 2 (gut 40 € ohne Zähler),
- einen Rechner mit Terminal (macOS, Linux oder Windows 10/11 – `ssh` und `scp` sind überall
  schon dabei),
- etwas Löterfahrung, oder ein Steckbrett und Dupont-Kabel.

Nur WLAN oder nur Bluetooth? Beides läuft immer gleichzeitig; nutze, was dir lieber ist.
Display und Tasten sind praktisch, aber nicht nötig: Ohne sie läuft die Brücke genauso (dann
Abschnitt 6.6 überspringen).

> **Sicherheit: bitte lesen.** Über **WLAN** ist die Brücke mit einem **Kopplungscode**
> geschützt: Die Verbindung an Port 3333 ist verschlüsselt (TLS), und nur wer den Code vom
> Display kennt, kann mit dem Zähler sprechen. Über **Bluetooth** muss sich jedes Gerät einmal
> **koppeln**: Dabei zeigt das Display einen sechsstelligen Code, den du am Telefon oder Mac
> eintippst. Danach ist die Verbindung verschlüsselt; ungekoppelte Geräte in Funkreichweite
> können weder mitlesen noch Befehle schicken.
>
> - Gib die Codes nur auf deinen eigenen Geräten ein. Ist ein Gerät verloren gegangen,
>   erzeuge am Display einen neuen Kopplungscode und lösche die Bluetooth-Kopplungen
>   (Abschnitt 7, „Bedienung am Pi“).
> - Dient der GMC-800 als Warngerät, prüfe Alarm-Einstellungen gelegentlich am Gerät selbst.
> - Das Setup schaltet **automatische Sicherheitsupdates** ein (Abschnitt 6.5). Starte den Pi
>   gelegentlich neu, damit Kernel- und Bibliotheksupdates wirksam werden. Per SSH kommst du nur
>   mit deinem Schlüssel auf den Pi (Abschnitte 4 und 6.5).

---

## 1. Deine Namen festlegen

Überall unten stehen Platzhalter. Lege sie jetzt fest und schreib sie dir auf:

| Platzhalter | Bedeutung | Beispiel | Regeln |
|---|---|---|---|
| `<PINAME>` | Name des Pi im Netz, Bluetooth-Name **und** Name des Hotspots | `geigerbox` | nur Kleinbuchstaben und Ziffern, **kein Bindestrich** (die Bluetooth-Brücke verträgt ihn nicht); höchstens 12 Zeichen (länger ist für Bluetooth nicht getestet) |
| `<BENUTZER>` | Benutzername auf dem Pi | `anna` | Kleinbuchstaben |
| `<SCHLÜSSEL>` | Datei deines SSH-Schlüssels | `~/.ssh/pibruecke` (Windows: `$HOME\.ssh\pibruecke`) | |

Im Terminal setzt du einmal eine Abkürzung, damit du die Befehle unten unverändert
kopieren kannst:

macOS/Linux:

```bash
PI=<BENUTZER>@<PINAME>.local
```

Windows (PowerShell):

```powershell
$PI = "<BENUTZER>@<PINAME>.local"
```

Beispiel: `PI=anna@geigerbox.local`. Öffnest du später ein neues Terminalfenster, die Zeile
noch einmal eingeben.

---

## 2. Teile

| Anzahl | Teil | Hinweis |
|---|---|---|
| 1 | Raspberry Pi Zero W **oder WH** | WH = Stiftleiste schon eingelötet. Zero 2 W sollte gehen, ist nicht getestet. |
| 1 | microSD-Karte ≥ 8 GB | |
| 1 | Netzteil 5 V ≥ 2 A, Micro-USB | |
| 1 | USB-OTG-Adapter Micro-USB → USB-A | der Pi Zero hat nur Micro-USB |
| 1 | USB-Kabel des GMC-800 | liegt dem Zähler bei |
| 1 | LCD 16×2 mit HD44780, **ohne** I2C-Platine | z. B. aus Arduino-Starterkits; jeder Zeichensatz geht, Umlaute bringt die Brücke selbst mit |
| 1 | Poti 10 kΩ | Kontrast |
| 1 | Widerstand 220 Ω | Hintergrundlicht |
| 4 | Taster 6×6 mm | auf, ab, Eingabe, Aus |
| 1 | LED 5 mm + Widerstand 330 Ω | WLAN-Anzeige |
| – | Dupont-Kabel Buchse/Buchse oder Litze | |

Optional: ein Poti 500 Ω–1 kΩ für die Helligkeit und ein 3D-gedrucktes Gehäuse (Abschnitt 8).

---

## 3. Verdrahtung

Die Angaben gelten für die 40-polige Stiftleiste des Pi: **GPIO-Nummer / Stift**. Stift 1 ist
das quadratische Lötauge; ungerade Stifte liegen auf der Innenseite, gerade am Rand.

| Stift | Signal | geht an |
|---:|---|---|
| 2 | 5 V | LCD 2 (VDD) **und** ein Ende des Kontrast-Potis |
| 4 | 5 V | 220 Ω → LCD 15 (A, Licht +) |
| 5 | GPIO3 | Aus-Taster → Stift 9 |
| 6 | GND | LCD 1 (VSS) **und** anderes Ende des Kontrast-Potis |
| 11 | GPIO17 | 330 Ω → LED, langes Bein; kurzes Bein → Stift 25 (GND) |
| 12 | GPIO18 | LCD 14 (D7) |
| 13 | GPIO27 | LCD 13 (D6) |
| 14 | GND | LCD 5 (RW) |
| 15 | GPIO22 | LCD 12 (D5) |
| 16 | GPIO23 | LCD 11 (D4) |
| 18 | GPIO24 | LCD 6 (E) |
| 20 | GND | LCD 16 (K, Licht −) |
| 22 | GPIO25 | LCD 4 (RS) |
| 29 | GPIO5 | Taster **auf** → Stift 30 (GND) |
| 31 | GPIO6 | Taster **ab** → Stift 30 (GND) |
| 33 | GPIO13 | Taster **Eingabe** → Stift 34 (GND) |

Mittlerer Anschluss (Schleifer) des Kontrast-Potis → LCD 3 (V0). LCD 7–10 bleiben frei.

Wichtig:

- **LCD 5 (RW) muss an GND.** Dann schickt das 5-V-Display nie Spannung an den Pi zurück.
- **LCD 16 (K) an GND** – sonst bleibt das Display dunkel.
- Die Taster brauchen keine Widerstände.
- Helligkeits-Poti (optional) nur **zusätzlich** zum 220 Ω in die Leitung zu LCD 15.
- Der Aus-Knopf fährt den Pi sauber herunter; nochmal drücken startet ihn wieder.
- Am Pi Zero: Netzteil an die Buchse **PWR IN**, GMC-800 (über OTG-Adapter) an die Buchse **USB**.

Lieber andere GPIOs? Geht – siehe Abschnitt 9.

---

## 4. SD-Karte vorbereiten

1. **SSH-Schlüssel** anlegen (einmalig, im Terminal):
   ```bash
   ssh-keygen -t ed25519 -f <SCHLÜSSEL>
   ```
   Mit dem Schlüssel meldest du dich am Pi an. Eine Anmeldung per Passwort schaltet das Setup
   später ab (Abschnitt 6.5), damit niemand im selben WLAN Passwörter durchprobieren kann.
   Bewahre die Schlüsseldatei gut auf; ohne sie kommst du nur noch über Bildschirm und Tastatur
   am Pi oder durch neues Einrichten der SD-Karte hinein.
2. Den **Raspberry Pi Imager** von raspberrypi.com installieren und starten:
   - Gerät: **Raspberry Pi Zero W**
   - Betriebssystem: **Raspberry Pi OS Lite (32-bit)** (unter „Raspberry Pi OS (other)“)
   - Einstellungen anpassen:
     - Hostname: `<PINAME>`
     - Benutzer `<BENUTZER>` mit Passwort (brauchst du für `sudo`)
     - WLAN: dein Heimnetz, Land richtig einstellen
     - Zeitzone und Tastatur
     - SSH aktivieren, **nur** Anmeldung mit öffentlichem Schlüssel: Inhalt von `<SCHLÜSSEL>.pub`
3. Schreiben, Karte in den Pi, Netzteil anstecken. Der erste Start dauert ein paar Minuten.

Ab hier verwenden alle Befehle die Abkürzung `$PI` aus Abschnitt 1. Klappt die Verbindung?

```bash
ssh -i <SCHLÜSSEL> $PI hostname
```

Antwortet der Pi mit `<PINAME>`, passt alles. Findet der Rechner `<PINAME>.local` nicht
(manche Router, ältere Windows-Versionen), schau im Router nach der IP-Adresse des Pi und
setze `PI=<BENUTZER>@<IP-Adresse>`.

---

## 5. Software herunterladen

Lade die aktuelle Version von GitHub: auf der Seite des Projekts unter **Releases** das Archiv
„Source code (zip)“, oder mit git:

```bash
git clone https://github.com/conquerorofbits/gmc800bridge.git
```

Im Ordner liegen:

| Ordner/Datei | Inhalt |
|---|---|
| `ble-gmc/` | Bluetooth-Brücke, verschlüsselter WLAN-Zugang mit Kopplungscode (stunnel) und die Regel, die den GMC-800 als `/dev/gmc800` einbindet |
| `wlan-menu/` | Display-Menü, Tasten, Hotspot, Start- und Abschaltmeldung |
| `speedup-boot.sh` | macht den Start des Pi etwa doppelt so schnell |
| `rename-pi.sh` | setzt deinen Namen auch für Bluetooth |
| `gehaeuse/` | optionales Gehäuse für den 3D-Druck (Abschnitt 8) |
| `VERSION` | Version; zeigt das Display unter **Info** |

Im Terminal in den Ordner wechseln, z. B.:

```bash
cd ~/Downloads/gmc800bridge
```

(Das Archiv aus den Releases entpackt sich als `gmc800bridge-<Version>`; dann diesen Ordner nehmen.)

---

## 6. Software einrichten

### 6.1 System aktualisieren und Pakete installieren

```bash
ssh -t -i <SCHLÜSSEL> $PI 'sudo apt update && sudo apt full-upgrade -y'
```

```bash
ssh -t -i <SCHLÜSSEL> $PI 'sudo apt install -y ser2net stunnel4 unattended-upgrades python3-serial python3-dbus python3-gi python3-libgpiod dnsmasq-base hostapd gcc linux-libc-dev avahi-daemon'
```

`sudo` fragt nach dem Passwort aus dem Imager. Das dauert auf dem Zero W eine Weile.

### 6.2 Dateien auf den Pi kopieren

```bash
ssh -i <SCHLÜSSEL> $PI 'mkdir -p ~/gmc800bridge'
scp -i <SCHLÜSSEL> -r VERSION ble-gmc wlan-menu speedup-boot.sh rename-pi.sh "${PI}:gmc800bridge/"
```

(Die Schreibweise `"${PI}:"` funktioniert im Terminal von macOS/Linux und in PowerShell.)

### 6.3 Aus-Knopf und WLAN-LED

Am Pi anmelden:

```bash
ssh -i <SCHLÜSSEL> $PI
```

Die folgenden Befehle laufen jetzt **auf dem Pi**:

```bash
printf '\n# gmc800bridge: Aus-Knopf (GPIO3) und WLAN-LED (GPIO17)\ndtoverlay=gpio-shutdown,gpio_pin=3\ndtoverlay=gpio-led,gpio=17,label=wlan,trigger=netdev\n' | sudo tee -a /boot/firmware/config.txt
```

```bash
echo 'SUBSYSTEM=="leds", KERNEL=="wlan", ACTION=="add", ATTR{trigger}="netdev", ATTR{device_name}="wlan0", ATTR{link}="1", ATTR{tx}="1", ATTR{rx}="1", ATTR{interval}="50"' | sudo tee /etc/udev/rules.d/90-wlan-led.rules
```

### 6.4 WLAN stabil halten

```bash
printf '[connection]\nwifi.powersave = 2\n' | sudo tee /etc/NetworkManager/conf.d/wifi-powersave-off.conf
```

### 6.5 Zugang über WLAN (mit Kopplungscode) und Bluetooth

```bash
sudo bash ~/gmc800bridge/ble-gmc/setup.sh
```

Das Skript richtet die Bluetooth-Brücke ein, stellt `ser2net` so ein, dass es nur noch auf dem Pi
selbst erreichbar ist (die bisherige Einstellung sichert es als `/etc/ser2net.yaml.vor-gmc800`),
und setzt `stunnel` davor: Port 3333 nimmt nur noch verschlüsselte Verbindungen mit dem
**Kopplungscode** an. Den Code erzeugt das Skript beim ersten Mal zufällig und zeigt ihn ganz am
Ende an, zum Beispiel `ABCD-EFGH-JKMN-PQRS`. Später zeigt ihn das Display (Menü
„Kopplungscode“) oder dieser Befehl:

```bash
sudo gmc800-code
```

Am Ende sollten `ble-gmc active`, `ser2net active` und `gmc800-tls active` dastehen.

Bluetooth verlangt eine Kopplung mit Code (Bluetooth LE Secure Connections). Den Code würfelt
der Pi bei jeder Kopplung neu und zeigt ihn auf dem Display; ohne Display steht er im Protokoll
(`sudo journalctl -u ble-gmc -f`). Klassisches Bluetooth schaltet das Skript ab, die Brücke
braucht nur Bluetooth LE. Gekoppelte Geräte zeigt dieser Befehl:

```bash
gmc800-kopplung
```

**SSH nur mit Schlüssel:** Das Skript schaltet die Anmeldung per Passwort ab (Datei
`/etc/ssh/sshd_config.d/10-gmc800bridge.conf`), sobald für deinen Benutzer ein Schlüssel auf dem
Pi liegt; sonst warnt es und lässt alles, wie es ist. `sudo` fragt weiter nach deinem Passwort.

**Automatische Updates:** Das Skript installiert `unattended-upgrades` und schaltet es ein. Der
Pi holt dann einmal am Tag die Korrekturen für Raspberry Pi OS (Sicherheitsupdates für Bluetooth,
TLS, Netzwerk und Kernel) und spielt sie ein; neue Hauptversionen kommen so nicht. Deine
Einstellungen (etwa für `ser2net` und Bluetooth) bleiben dabei erhalten. Neu gestartet wird nicht
automatisch: Starte den Pi ab und zu neu (Aus-Knopf drücken, kurz warten und nochmal drücken, oder `sudo reboot`).
Ob ein Neustart fällig ist und wann zuletzt aktualisiert wurde, zeigt:

```bash
gmc800-updates
```

Möchtest du lieber selbst aktualisieren, schalte es mit `sudo gmc800-updates --aus` aus (oder
richte gleich mit `sudo bash ~/gmc800bridge/ble-gmc/setup.sh --ohne-updates` ein) und führe dann regelmäßig
`sudo apt update && sudo apt full-upgrade` aus. Das Setup lässt die Updates auch bei einem
späteren Aufruf aus; wieder einschalten mit `sudo gmc800-updates --an`.

Hattest du die Brücke schon mit einer älteren Version aufgebaut (auch mit dem früheren
„Tickerling-Pi-Paket“)? Dann genügt es, die neue Version zu kopieren (Abschnitt 6.2) und diesen
Schritt sowie 6.6 zu wiederholen; alte Dateinamen stellt das Skript selbst um. Kam deine Brücke
noch ohne Kopplungscode, braucht die App danach den Kopplungscode, und über Bluetooth muss sich
jedes Gerät einmal neu koppeln. War die Brücke dort schon als Gerät gespeichert, sie vorher in den
Bluetooth-Einstellungen ignorieren bzw. entfernen.

### 6.6 Display, Tasten und Hotspot

```bash
sudo bash ~/gmc800bridge/wlan-menu/setup.sh
```

Das Display zeigt danach dein WLAN und die IP-Adresse. Siehst du nichts, am Kontrast-Poti
drehen. Das Skript legt auch den Hotspot an: Name = `<PINAME>`, Passwort zufällig. Das
Passwort zeigt das Display beim Einschalten des Hotspots; du kannst es auch ändern
(Abschnitt 9).

### 6.7 Deinen Namen für Bluetooth setzen

Die Bluetooth-Brücke meldet sich zunächst als `gmc800bridge`. Auf deinen Namen umstellen:

```bash
sudo bash ~/gmc800bridge/rename-pi.sh <PINAME> gmc800bridge
```

(Heißt dein Pi zufällig `gmc800bridge`, diesen Schritt auslassen.)

### 6.8 Schneller starten und neu starten

```bash
sudo bash ~/gmc800bridge/speedup-boot.sh
```

```bash
sudo reboot
```

Nach etwa 20 Sekunden steht „`<PINAME>` / startet ...“ auf dem Display, nach etwa einer
Minute das Menü.

---

## 7. App verbinden

GMC-800 per OTG-Adapter an die Buchse **USB** des Pi stecken und einschalten.

In der App die Verbindung eintragen (Beispiel Tickerling, Tab **Gerät**):

| Verbindung | Eintragen |
|---|---|
| **Netzwerk** (WLAN) | `<PINAME>.local` oder die IP-Adresse vom Display; Port 3333 ist voreingestellt. Darunter den **Kopplungscode** vom Display eintragen (Groß-/Kleinschreibung und Bindestriche egal).  |
| **Bluetooth** | `<PINAME>`. Beim ersten Verbinden fragt das System nach einem Code: den sechsstelligen **Bluetooth-Code** vom Display eintippen. |
| **Hotspot** (unterwegs) | am Pi Menü → „Hotspot an“, Telefon mit dem WLAN `<PINAME>` verbinden, in der App **Netzwerk** `10.42.0.1` und denselben Kopplungscode |

Dann in der App die Geräteinformationen lesen – erscheinen Modell und Seriennummer, ist alles fertig.

Es kann immer nur ein Gerät zur Zeit mit dem Zähler sprechen. Ein zweites bekommt die Meldung
„belegt“; über Bluetooth wird die Brücke spätestens 15 s nach dem letzten Abruf wieder frei.

### Bedienung am Pi

| Anzeige | auf / ab | Eingabe | Eingabe lang |
|---|---|---|---|
| Status (WLAN, IP) | – | Menü | Menü |
| Menü (Hotspot, Kopplungscode, Bluetooth, WLAN-LED, WLAN, Info, Zurück) | blättern | wählen | zurück |
| Info (Version und Datum) | zurück | zurück | zurück |
| Kopplungscode | – | zurück | neuen Code erzeugen (mit Rückfrage) |
| Bluetooth (Zahl der gekoppelten Geräte) | – | alle entkoppeln (mit Rückfrage) | – |
| Bluetooth-Code (erscheint beim Koppeln von selbst) | ausblenden | ausblenden | ausblenden |
| WLAN-Liste | blättern | verbinden | zurück |
| Passwort | Zeichen wählen | Zeichen übernehmen | fertig |

Nach 2 Minuten ohne Taste springt das Menü zurück, und die IP-Adresse wandert über das
Display.

Ein **neuer Kopplungscode** macht den alten sofort ungültig: Alle Telefone, Tablets und Macs
brauchen dann den neuen. Das ist der Weg, wenn ein Gerät mit dem Code verloren gegangen ist.
Ohne Display geht es mit `sudo gmc800-code --neu`.

Für Bluetooth gilt dasselbe mit **Bluetooth → alle entkoppeln** (ohne Display:
`sudo gmc800-kopplung --loeschen`). Danach müssen deine Geräte die Brücke in ihren
Bluetooth-Einstellungen ignorieren bzw. entfernen und sich neu koppeln.

---

## 8. Gehäuse (optional)

Unter `gehaeuse/` liegt ein Modell für den 3D-Druck (Unterteil, Deckel mit
Display-Fenster, Tastenträger, Tastenkappen) samt eigener Anleitung. Vor dem Druck die dort
genannten Maße an deinem Display nachmessen – LCD-Module unterscheiden sich. Die STL-Dateien
erzeugt `gehaeuse/export.sh` mit OpenSCAD.

---

## 9. Nach deinem Geschmack anpassen

Alle Änderungen auf dem Pi, danach `sudo systemctl daemon-reload` und `sudo reboot`.

| Was | Wo |
|---|---|
| Name des Pi | `sudo bash ~/gmc800bridge/rename-pi.sh NEUERNAME ALTERNAME` (ohne Bindestrich), danach in der App eintragen. Der Hotspot behält seinen Namen: `ssid=` in `/etc/gmc800-hotspot/hostapd.conf` |
| Hotspot-Passwort | `wpa_passphrase=` in `/etc/gmc800-hotspot/hostapd.conf` (mindestens 8 Zeichen) |
| Hotspot-Land/Kanal | `country_code=` und `channel=` in derselben Datei |
| GPIOs für Display | `--lcd-pins RS,E,D4,D5,D6,D7` in `/etc/systemd/system/wlan-menu.service` **und** `-p …` in `lcd-boot.service`, `lcd-poweroff.service`, `lcd-reboot.service` (gleicher Ordner) |
| GPIOs für Tasten | `--keys auf,ab,Eingabe` in `wlan-menu.service` |
| Bildschirmschoner | `--saver SEKUNDEN` in `wlan-menu.service` ergänzen |
| Licht im Schoner aus | Hintergrundlicht über einen Transistor (z. B. BC547, Basis über 1 kΩ an einen freien GPIO) schalten und `--light-pin GPIO` ergänzen |
| WLAN-LED | im Menü „WLAN-LED zeigt“: alle Pakete oder nur gesendete |
| Aus-Knopf / LED auf anderem GPIO | `gpio_pin=` bzw. `gpio=` in `/boot/firmware/config.txt` |

GPIO2 und GPIO3 (Stift 3 und 5) haben feste Pull-up-Widerstände; GPIO3 ist der einzige Pin,
der den Pi aus dem ausgeschalteten Zustand weckt – deshalb liegt der Aus-Knopf dort.

---

## 10. Wenn etwas nicht klappt

| Zeichen | Was tun |
|---|---|
| Display dunkel | LCD 16 (K) an GND? LCD 15 (A) über 220 Ω an 5 V? |
| Display hell, aber leer | Kontrast-Poti drehen |
| nur Kästchen in Zeile 1 | Leitungen zu RS, E, D4–D7 prüfen; RW an GND? |
| App: „kein Gerät gefunden“ (Bluetooth) | Name genau wie am Pi? `systemctl is-active ble-gmc` auf dem Pi; Bluetooth-Erlaubnis für die App in den Einstellungen |
| App: Netzwerk geht nicht | IP-Adresse vom Display eintragen statt `.local`; Telefon im selben WLAN? |
| „verlangt einen Kopplungscode“ / „Kopplungscode passt nicht“ | Code vom Display (Menü „Kopplungscode“) in der App unter der Adresse eintragen |
| „Bluetooth-Kopplung … abgebrochen oder veraltet“ | Im Dialog den Code vom Display eintippen. Kommt die Meldung sofort, kennt die Brücke das Gerät nicht mehr (entkoppelt oder neu eingerichtet): am Telefon unter Einstellungen → Bluetooth `<PINAME>` ignorieren, am Mac in den Systemeinstellungen entfernen, dann neu verbinden |
| „meldet sich ein anderes Bluetooth-Gerät als die Brücke …“ | Die App kennt diesen Pi noch nicht (anderer Pi unter demselben Namen). Ist es deiner, in der App als neue Brücke übernehmen (Tickerling: Tab Gerät, **Als neue Brücke übernehmen**) |
| Mac findet die Brücke nach dem Entfernen nicht mehr | Bluetooth am Mac einmal aus- und wieder einschalten |
| kein Bluetooth-Code auf dem Display | auf dem Pi `sudo journalctl -u ble-gmc -f` – dort steht der Code auch |
| „antwortet nicht verschlüsselt“ | Die Brücke ist noch auf einem älteren Stand: Abschnitt 6.5 wiederholen. Oder in der App das Feld Kopplungscode leeren |
| SSH: „Permission denied (publickey)“ | `-i <SCHLÜSSEL>` vergessen oder falsche Schlüsseldatei; Passwort-Anmeldung ist abgeschaltet (Abschnitt 6.5) |
| „GMC-800 nicht verfügbar“ | OTG-Adapter an **USB** (nicht PWR IN)? Zähler an? Auf dem Pi: `ls -l /dev/gmc800` |
| „belegt“ | ein anderes Gerät liest gerade; warten oder dort trennen |
| Pi im Heimnetz nicht erreichbar | am Display WLAN prüfen oder wechseln; notfalls „Hotspot an“ und `ssh -i <SCHLÜSSEL> <BENUTZER>@10.42.0.1` |
| Start nach `speedup-boot.sh` ohne WLAN | „Hotspot an“, verbinden, `ssh -i <SCHLÜSSEL> <BENUTZER>@10.42.0.1`, dann `sudo bash ~/gmc800bridge/speedup-boot.sh --zurueck` und `sudo reboot` |

Diagnose auf dem Pi:

```bash
for s in ser2net gmc800-tls ble-gmc wlan-menu; do printf "%-10s %s\n" $s $(systemctl is-active $s); done
```

```bash
journalctl -u ble-gmc -u gmc800-tls -u wlan-menu -n 30 --no-pager
```

Das Protokoll geht beim Neustart verloren – also vorher nachsehen.

---

## 11. Schnittstelle

So stellt die Brücke den Zähler bereit; jede App, die das spricht, kann sie nutzen.

- **WLAN:** TCP-Port **3333**, TLS 1.2 mit Pre-Shared Key (`TLS_PSK_WITH_AES_128_GCM_SHA256`,
  Identität `tickerling`, Schlüssel = Kopplungscode als 16 ASCII-Zeichen ohne Bindestriche).
  Darin der rohe serielle Datenstrom des GMC-800 (ser2net, 115200 Baud 8N1). Ist der Zähler
  belegt, kommt `Port already in use` bzw. `Device open failure: …` als erste Zeile, dann wird getrennt.
- **Bluetooth LE:** Nordic UART Service `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` mit RX `…0002`
  (write) und TX `…0003` (notify), dazu `…0004` (read: Anmeldung, `OK` oder `BELEGT: …`) und
  `…0005` (read: Info-Text). Alle Merkmale nur gekoppelt (LE Secure Connections, Code am Display).
  Ein Client zur Zeit; frei bei „Notify aus“, Trennen oder 15 s ohne Schreiben.
- Der Info-Text hat die Form `tickerling-pi;stand=2;version=…;datum=…`. Das Format und die
  PSK-Identität bleiben wegen älterer App-Versionen so.

## 12. Lizenz, Haftung, Support

- Lizenz: [MIT](LICENSE). Die Software wird ohne jede Gewährleistung bereitgestellt.
- Kein Support und keine Zusage zu Updates. Issues und Pull Requests sind willkommen; ob und
  wann sie bearbeitet werden, ist offen.
- Raspberry Pi OS und seine Pakete aktualisierst du selbst bzw. über die automatischen Updates
  (Abschnitt 6.5); die kommen von Raspberry Pi und Debian, nicht von diesem Projekt.
- GQ und GMC-800 sind Marken der GQ Electronics LLC, Raspberry Pi ist eine Marke der Raspberry Pi
  Ltd., Bluetooth® eine Marke der Bluetooth SIG, Inc. Dieses Projekt steht in keiner Verbindung zu
  ihnen.
