#!/usr/bin/env python3
"""WLAN-Auswahl am Pi "gmc800bridge": 2-zeiliges LCD (HD44780, parallel im 4-Bit-Modus) und drei
Tasten (auf, ab, Eingabe). Verbindet über NetworkManager (nmcli).

Bedienung
- Statusanzeige: Zeile 1 WLAN-Name, Zeile 2 IP-Adresse. Eingabe öffnet das Menü.
- Menü: „Hotspot an/aus“, „Kopplungscode“, „Bluetooth“, „WLAN-LED zeigt“, „WLAN“, „Info“, „Zurück“; auf/ab
  blättern, Eingabe wählt, lange Eingabe = zurück.
- WLAN: sucht und zeigt die Netzliste (nach Signalstärke): auf/ab blättern, Eingabe verbindet.
  Gespeicherte Netze verbinden ohne Passwort, offene Netze ebenso, sonst folgt die
  Passworteingabe. Am Ende der Liste: „Neu suchen“ und „Zurück“ (ins Menü). Lange Eingabe =
  zurück ins Menü. Nach erfolgreicher Verbindung erscheint wieder die Statusanzeige.
- Passworteingabe: auf/ab wählt das Zeichen an der Schreibmarke (gedrückt halten blättert
  schnell), Eingabe übernimmt es. Sonderzeichen in der Liste: <Fertig>, <Löschen>,
  <Abbruch>. Lange Eingabe = Fertig.
- Hotspot: Im Menü schaltet „Hotspot an“ ein eigenes WLAN des Pi ein (Dienst
  gmc800-hotspot: hostapd mit WPA2, dnsmasq vergibt Adressen aus 10.42.0.0/24, der Pi ist
  10.42.0.1). Name und Passwort (aus /etc/gmc800-hotspot/hostapd.conf) stehen auf dem LCD. Das Funkmodul kann nur eins: Solange der Hotspot läuft, ist
  der Pi nicht mit einem anderen WLAN verbunden. „Hotspot aus“ kehrt zu einem gespeicherten
  Netz zurück. Nach einem Neustart ist der Hotspot aus.
- Kopplungscode: zeigt den Code für die verschlüsselte Netzwerkverbindung (stunnel, Dienst
  gmc800-tls; Datei /etc/gmc800-tls/psk) auf zwei Zeilen, so wie er in der App eingetippt
  wird. Eingabe = zurück. Lange Eingabe fragt „Neuer Code?“: Dann erzeugt gmc800-code einen
  neuen Code, und jedes bisher gekoppelte Gerät braucht ihn neu (z. B. nach Verlust eines
  Telefons).
- Bluetooth-Kopplung: Koppelt sich ein Telefon über Bluetooth, meldet ble-gmc den
  sechsstelligen Code über das Datagramm-Socket /run/wlan-menu/anzeige.sock („code <Ziffern>
  <Name>“, „ende“). Er erscheint sofort über jedem Bildschirm (auch dem Schoner), bis die
  Kopplung endet, eine Taste gedrückt wird oder 40 s vergehen.
- Bluetooth: zeigt die Zahl der gekoppelten Geräte; Eingabe fragt „Alle entkoppeln?“ und
  löscht sie mit gmc800-kopplung (z. B. nach Verlust eines Telefons). Die Geräte müssen die
  Brücke danach in ihren Bluetooth-Einstellungen ignorieren.
- Info: zeigt Version und Datum der Brücke aus
  /usr/local/share/gmc800bridge/info (geschrieben von ble-gmc/setup.sh). Eingabe = zurück.
- WLAN-LED: Im Menü schaltet „WLAN-LED zeigt“ mit Eingabe zwischen „alle Pakete“ und
  „nur gesendete“ um (Trigger netdev, rx an/aus). Die Wahl steht in /var/lib/wlan-menu/led
  und gilt nach einem Neustart wieder, sobald der Dienst läuft.
- Bildschirmschoner: nach 2 Minuten ohne Tastendruck wird jedes offene Untermenü (auch eine
  angefangene Passworteingabe) verlassen; die IP-Adresse wandert dann alle 5 s an eine
  zufällige Stelle. Mit --light-pin (Hintergrundlicht über Transistor) geht zusätzlich das
  Licht aus. Der nächste Tastendruck beendet den Schoner (ohne weitere Wirkung) und zeigt
  den Status.

Aufruf: wlan-menu [--lcd-pins 25,24,23,22,27,18] [--light-pin N] [--cols 16] [--keys 5,6,13]
                  [--ifname wlan0]
        wlan-menu --sim [--fake-nm]   (LCD im Terminal, Tasten w/s/Eingabe bzw. e, l = lang)
Benötigt: python3-libgpiod (v2); läuft als root (nmcli, GPIO).
Ohne Tastendruck schläft der Dienst: Tasten kommen als Kernel-Flanken (libgpiod), der
Netzzustand über „nmcli device monitor“, dazu eine Abfrage pro Minute.
Bei SIGTERM endet der Dienst geordnet und löscht das LCD. Die Meldungen beim Herunterfahren
(„Heruntergefahren / Strom trennen“, „Neustart ...“) schreiben danach lcd-poweroff.service
bzw. lcd-reboot.service mit lcd-text. Das Hintergrundlicht hängt ohne --light-pin fest an
5 V und bleibt an, solange Strom anliegt.
"""
import argparse
import os
import random
import queue
import signal
import subprocess
import sys
import threading
import time

UP, DOWN, ENTER, ENTER_LONG = "auf", "ab", "eingabe", "eingabe-lang"

LONG_PRESS = 1.2        # s, Eingabe lang
REPEAT_DELAY = 0.5      # s bis zur ersten Wiederholung bei gehaltenem auf/ab
REPEAT_SLOW = 0.15      # s zwischen Wiederholungen
REPEAT_FAST = 0.05      # s zwischen Wiederholungen nach FAST_AFTER
FAST_AFTER = 2.0        # s gehalten
DEBOUNCE = 0.03         # s stabiler Pegel
SAVER_TIMEOUT = 120     # s ohne Taste bis zum Bildschirmschoner (--saver)
SAVER_STEP = 5.0        # s, so lange bleibt der Text des Schoners an einer Stelle
STATUS_REFRESH = 60.0   # s, zusätzlich zu den Meldungen von „nmcli device monitor“
NET_SETTLE = 1.0        # s nach der letzten Änderungsmeldung neu abfragen
SCROLL_STEP = 0.4       # s je Zeichen Laufschrift
CONNECT_TIMEOUT = 45    # s für nmcli
HOTSPOT_UNIT = "gmc800-hotspot.service"     # eigenes WLAN (hostapd), siehe gmc800-hotspot
HOTSPOT_CONF = "/etc/gmc800-hotspot/hostapd.conf"
HOTSPOT_ADDR = "10.42.0.1"
LED_DIR = "/sys/class/leds"                # WLAN-LED (gpio-led, Trigger netdev), siehe --led
LED_STATE = "/var/lib/wlan-menu/led"       # gespeicherte Wahl: "alle" oder "gesendet"
LED_ALL, LED_TX = "alle", "gesendet"
CODE_FILE = "/etc/gmc800-tls/psk"           # Kopplungscode (gmc800-code), Zeile "tickerling:<Code>"
CODE_TOOL = "/usr/local/bin/gmc800-code"
PAIR_TOOL = "/usr/local/bin/gmc800-kopplung"   # Bluetooth-Kopplungen zählen/löschen
DISPLAY_SOCKET = "/run/wlan-menu/anzeige.sock" # ble-gmc meldet hier Bluetooth-Kopplungscodes
DISPLAY_GROUP = "gmc800ble"                     # Benutzer/Gruppe von ble-gmc, darf dorthin schreiben
STAND_FILE = "/usr/local/share/gmc800bridge/info"   # Version, siehe show_info
PAIR_SHOW = 40          # s, so lange bleibt ein Bluetooth-Kopplungscode höchstens stehen

PASSWORD_CHARS = ("abcdefghijklmnopqrstuvwxyz"
                  "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                  "0123456789"
                  " !\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
DONE, DELETE, CANCEL = "<Fertig>", "<Löschen>", "<Abbruch>"
GPIO_CHIP = "/dev/gpiochip0"
NET = "netz"            # internes Ereignis: NetworkManager meldet eine Änderung
PAIR = "kopplung"       # internes Ereignis (Tupel): (PAIR, Code, Gerätename) bzw. (PAIR, None, None) = Ende


def log(text):
    print(text, flush=True)


# ---------------------------------------------------------------- Anzeige

# Umlaute, ß und ° als eigene Zeichen im CGRAM (Codes 0–7), weil die Zeichensatz-ROMs der
# HD44780-Displays verschieden sind (A00 japanisch, A02 europäisch, kyrillische Nachbauten):
# Auf denselben Codes liegen dort Umlaute, Akzentbuchstaben oder Pfeile. Je Zeichen 8 Zeilen
# zu 5 Punkten, die letzte bleibt für die Schreibmarke frei. Gleiche Muster in lcd-text.c.
LCD_GLYPHS = (
    ("ä", (0x0A, 0x00, 0x0E, 0x01, 0x0F, 0x11, 0x0F, 0x00)),
    ("ö", (0x0A, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E, 0x00)),
    ("ü", (0x0A, 0x00, 0x11, 0x11, 0x11, 0x13, 0x0D, 0x00)),
    ("Ä", (0x0A, 0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x00)),
    ("Ö", (0x0A, 0x0E, 0x11, 0x11, 0x11, 0x11, 0x0E, 0x00)),
    ("Ü", (0x0A, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E, 0x00)),
    ("ß", (0x0C, 0x12, 0x12, 0x14, 0x12, 0x11, 0x16, 0x00)),
    ("°", (0x0C, 0x12, 0x12, 0x0C, 0x00, 0x00, 0x00, 0x00)),
)
# → und ← stehen in den gängigen ROMs auf 0x7E und 0x7F.
LCD_MAP = {ch: code for code, (ch, _) in enumerate(LCD_GLYPHS)} | {"→": 0x7E, "←": 0x7F}


def lcd_bytes(text):
    out = []
    for ch in text:
        if ch in LCD_MAP:
            out.append(LCD_MAP[ch])
        elif 32 <= ord(ch) < 127:
            out.append(ord(ch))
        else:
            out.append(ord("?"))
    return out


class Lcd:
    """HD44780 parallel im 4-Bit-Modus direkt an den GPIOs (RS, E, D4–D7; RW fest an GND).

    Nur Schreiben: Da RW an GND liegt, treibt das LCD die Datenleitungen nie, die 3,3-V-Pins
    des Pi sind also auch bei 5-V-Versorgung des LCD sicher. Statt das Busy-Flag zu lesen,
    wird nach jedem Befehl gewartet. Hintergrundlicht nur mit `light_pin` (über Transistor)
    schaltbar, sonst dauernd an.
    """

    def __init__(self, pins, cols, light_pin=None, chip=GPIO_CHIP):
        import gpiod
        from gpiod.line import Direction, Value
        self.on, self.off = Value.ACTIVE, Value.INACTIVE
        self.rs, self.e, *self.data = pins
        self.light_pin = light_pin
        lines = tuple(pins) + ((light_pin,) if light_pin is not None else ())
        self.req = gpiod.request_lines(chip, consumer="wlan-menu", config={
            lines: gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)})
        self.cols = cols
        self.dimmable = light_pin is not None
        self.light = False
        self.lines = [None, None]
        self.cursor = None
        self.backlight(True)
        time.sleep(0.05)                           # > 40 ms nach dem Einschalten
        for nibble, pause in ((0x03, 0.0045), (0x03, 0.0002), (0x03, 0.0002), (0x02, 0.0002)):
            self._nibble(nibble, 0)                # Rücksetzfolge laut Datenblatt, dann 4 Bit
            time.sleep(pause)
        for cmd in (0x28, 0x08, 0x01, 0x06, 0x0C):  # 4 Bit/2 Zeilen, aus, löschen, Eintrag, an
            self._command(cmd)
        self._command(0x40)                        # CGRAM ab Adresse 0: eigene Zeichen laden
        for _, rows in LCD_GLYPHS:
            for row in rows:
                self._write(row, 1)
        self._command(0x80)                        # zurück ins DDRAM (Anzeige)

    def _nibble(self, nibble, rs):
        values = {self.rs: self.on if rs else self.off}
        for bit, pin in enumerate(self.data):
            values[pin] = self.on if (nibble >> bit) & 1 else self.off
        self.req.set_values(values)                # RS und Daten vor der Freigabe anlegen
        self.req.set_value(self.e, self.on)        # Freigabeimpuls ≥ 450 ns (ein Aufruf ≈ 170 µs)
        self.req.set_value(self.e, self.off)       # übernimmt bei fallender Flanke

    def _write(self, value, rs):
        self._nibble(value >> 4, rs)
        self._nibble(value & 0x0F, rs)
        time.sleep(0.00005)                        # Befehlsdauer 37 µs

    def _command(self, cmd):
        self._write(cmd, 0)
        if cmd in (0x01, 0x02):
            time.sleep(0.002)                      # Löschen/Home 1,52 ms

    def show(self, line1, line2, cursor=None):
        """Schreibt nur geänderte Zeilen; `cursor` = Spalte in Zeile 1 mit blinkender Marke."""
        for row, text in enumerate((line1, line2)):
            text = text[:self.cols].ljust(self.cols)
            if self.lines[row] != text:
                self._command(0x80 | (0x40 * row))
                for b in lcd_bytes(text):
                    self._write(b, 1)
                self.lines[row] = text
                self.cursor = "neu"   # Adresszähler verschoben
        if cursor != self.cursor:
            if cursor is None:
                self._command(0x0C)
            else:
                self._command(0x80 | min(cursor, self.cols - 1))
                self._command(0x0F)
            self.cursor = cursor

    def backlight(self, on):
        if on != self.light:
            self.light = on
            if self.light_pin is not None:
                self.req.set_value(self.light_pin, self.on if on else self.off)


class TerminalLcd:
    """Ersatzanzeige für --sim: druckt den Inhalt bei jeder Änderung."""

    def __init__(self, cols):
        self.cols = cols
        self.state = None
        self.light = True
        self.dimmable = True

    def show(self, line1, line2, cursor=None):
        state = (line1[:self.cols].ljust(self.cols), line2[:self.cols].ljust(self.cols), cursor, self.light)
        if state == self.state:
            return
        self.state = state
        l1, l2, cur, light = state
        mark = (" " * (cur + 1) + "^") if cur is not None else ""
        frame = "+" + "-" * self.cols + "+" + ("" if light else "  (dunkel)")
        sys.stdout.write(f"\r\n{frame}\r\n|{l1}|\r\n|{l2}|\r\n{frame}\r\n{mark}\r\n")
        sys.stdout.flush()

    def backlight(self, on):
        if on != self.light:
            self.light = on
            if self.state:
                l1, l2, cur, _ = self.state
                self.state = None
                self.show(l1, l2, cur)


# ---------------------------------------------------------------- Tasten

class Keys(threading.Thread):
    """Tasten gegen GND mit internen Pull-ups, ereignisgesteuert über libgpiod: Der Kernel
    entprellt und meldet Flanken; der Thread wartet darauf blockierend ohne Zeitlimit, solange
    keine Taste gedrückt ist. Nur bei gedrückter Taste wacht er für Wiederholungen (auf/ab
    gehalten) und „Eingabe lang“ auf. Ereignisse landen in `events`."""

    def __init__(self, pins, events, chip=GPIO_CHIP):
        super().__init__(daemon=True)
        import gpiod
        from datetime import timedelta
        from gpiod.line import Bias, Direction, Edge
        self.events = events
        self.names = dict(zip(pins, (UP, DOWN, ENTER)))
        self.falling = gpiod.EdgeEvent.Type.FALLING_EDGE
        self.req = gpiod.request_lines(chip, consumer="wlan-menu", config={
            tuple(pins): gpiod.LineSettings(direction=Direction.INPUT, edge_detection=Edge.BOTH,
                                            bias=Bias.PULL_UP,
                                            debounce_period=timedelta(seconds=DEBOUNCE))})
        self.down = {}       # Name -> gedrückt seit
        self.due = {}        # Name -> Zeitpunkt der nächsten Wiederholung bzw. „lang“
        self.long_sent = False

    def _edge(self, name, pressed, now):
        if pressed == (name in self.down):
            return                         # doppelte Meldung
        if pressed:
            self.down[name] = now
            if name == ENTER:
                self.long_sent = False
                self.due[name] = now + LONG_PRESS
            else:
                self.events.put(name)
                self.due[name] = now + REPEAT_DELAY
        else:
            del self.down[name]
            self.due.pop(name, None)
            if name == ENTER and not self.long_sent:
                self.events.put(ENTER)

    def _timers(self, now):
        for name, due in list(self.due.items()):
            if now < due:
                continue
            if name == ENTER:
                self.long_sent = True
                self.events.put(ENTER_LONG)
                del self.due[name]
            else:
                self.events.put(name)
                fast = now - self.down[name] >= FAST_AFTER
                self.due[name] = now + (REPEAT_FAST if fast else REPEAT_SLOW)

    def run(self):
        while True:
            now = time.monotonic()
            wait = max(0.0, min(self.due.values()) - now) if self.due else None
            if self.req.wait_edge_events(wait):   # None = ohne Zeitlimit
                now = time.monotonic()
                for ev in self.req.read_edge_events():
                    name = self.names.get(ev.line_offset)
                    if name is not None:
                        self._edge(name, ev.event_type == self.falling, now)
            self._timers(time.monotonic())


class TerminalKeys(threading.Thread):
    """Tasten für --sim: w/k = auf, s/j = ab, Eingabe/e = Eingabe, l = lang, q = Ende."""

    MAP = {"w": UP, "k": UP, "s": DOWN, "j": DOWN, "e": ENTER, "\r": ENTER, "\n": ENTER,
           "l": ENTER_LONG}

    def __init__(self, events):
        super().__init__(daemon=True)
        self.events = events

    def run(self):
        tty = sys.stdin.isatty()
        if tty:
            import termios
            import tty as ttymod
            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            ttymod.setraw(fd)
        try:
            while True:
                ch = sys.stdin.read(1)
                if ch == "" or ch in ("q", "\x03"):
                    break
                if ch == ".":            # Pause in Skripten
                    time.sleep(0.5)
                elif ch in self.MAP:
                    self.events.put(self.MAP[ch])
                    if not tty:
                        time.sleep(0.05)
        finally:
            if tty:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
            self.events.put("ende")


# ---------------------------------------------------------------- NetworkManager

def split_terse(line):
    """Teilt eine Zeile von `nmcli -t` an nicht maskierten Doppelpunkten."""
    fields, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


class Network:
    """Ein sichtbares WLAN."""

    def __init__(self, ssid, signal, security, active=False, profile=None):
        self.ssid, self.signal, self.security = ssid, signal, security
        self.active, self.profile = active, profile

    @property
    def open(self):
        return self.security in ("", "--")


class NM:
    def __init__(self, ifname):
        self.ifname = ifname
        self.ssids = {}      # Profilname -> SSID (ändert sich praktisch nie)

    def watch(self, events):
        """Legt bei jeder Zustandsänderung von `ifname` ein NET-Ereignis in `events`."""
        def run():
            while True:
                try:
                    proc = subprocess.Popen(["nmcli", "device", "monitor", self.ifname],
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                            text=True)
                    for _ in proc.stdout:
                        events.put(NET)
                    proc.wait()
                except OSError as e:
                    log(f"nmcli device monitor: {e}")
                time.sleep(10)
        threading.Thread(target=run, daemon=True).start()

    def _run(self, args, timeout=20):
        try:
            r = subprocess.run(["nmcli"] + args, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 1, "", "Zeitüberschreitung"
        return r.returncode, r.stdout, r.stderr.strip()

    def status(self):
        """(Verbindungsname oder None, IPv4-Adresse oder None)"""
        if self.hotspot_active():   # wlan0 gehört dann hostapd, NetworkManager meldet „unmanaged“
            return self.hotspot_info()[0] or "Hotspot", HOTSPOT_ADDR
        code, out, _ = self._run(["-t", "-f", "GENERAL.STATE,GENERAL.CONNECTION,IP4.ADDRESS",
                                  "dev", "show", self.ifname], timeout=5)
        if code != 0:
            return None, None
        con, ip, connected = None, None, False
        for line in out.splitlines():
            key, _, value = line.partition(":")
            if key == "GENERAL.STATE":
                connected = value.startswith("100")
            elif key == "GENERAL.CONNECTION" and value:
                con = value
            elif key.startswith("IP4.ADDRESS") and ip is None and value:
                ip = value.split("/")[0]
        if not connected:
            return None, None
        if con not in self.ssids:
            self.ssids[con] = self.ssid_of(con)
        return self.ssids[con] or con, ip

    def ssid_of(self, profile):
        code, out, _ = self._run(["-g", "802-11-wireless.ssid", "con", "show", profile], timeout=5)
        return out.strip() if code == 0 and out.strip() else None

    def profiles(self):
        """{SSID: Profilname} der gespeicherten WLAN-Profile."""
        code, out, _ = self._run(["-t", "-f", "NAME,TYPE", "con", "show"], timeout=10)
        result = {}
        if code != 0:
            return result
        for line in out.splitlines():
            name, typ = (split_terse(line) + [""])[:2]
            if typ == "802-11-wireless":
                ssid = self.ssid_of(name)
                if ssid and ssid not in result:
                    result[ssid] = name
        return result

    def scan(self):
        fields = ["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list"]
        code, out, err = self._run(fields + ["--rescan", "yes", "ifname", self.ifname], timeout=30)
        if code != 0:   # im Hotspot-Betrieb sucht das Funkmodul nicht: letzte Liste nehmen
            log(f"Suche fehlgeschlagen: {err}")
            code, out, err = self._run(fields + ["--rescan", "no", "ifname", self.ifname], timeout=10)
            if code != 0:
                return []
        profiles = self.profiles()
        best = {}
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) < 4 or not f[1]:
                continue   # versteckte Netze
            try:
                signal = int(f[2])
            except ValueError:
                signal = 0
            net = Network(f[1], signal, f[3], active=f[0] == "*", profile=profiles.get(f[1]))
            old = best.get(net.ssid)
            if old is None or net.signal > old.signal:
                net.active = net.active or (old.active if old else False)
                best[net.ssid] = net
            elif net.active:
                old.active = True
        return sorted(best.values(), key=lambda n: (not n.active, -n.signal))

    def connect(self, net, password=None):
        """Verbindet; gibt (ok, Meldung) zurück. Neue, gescheiterte Profile werden entfernt."""
        if net.profile and password is None:
            args = ["con", "up", "id", net.profile, "ifname", self.ifname]
            new_profile = False
        else:
            if net.profile:   # Passwort geändert: altes Profil ersetzen
                self._run(["con", "delete", "id", net.profile])
            args = ["dev", "wifi", "connect", net.ssid, "ifname", self.ifname]
            if password is not None:
                args += ["password", password]
            new_profile = True
        self.ssids.clear()
        before = set(self.profiles().values())
        log(f"Verbinde mit {net.ssid!r}" + (" (Profil " + net.profile + ")" if not new_profile else ""))
        code, out, err = self._run(["--wait", str(CONNECT_TIMEOUT)] + args, timeout=CONNECT_TIMEOUT + 10)
        if code == 0:
            log(f"Verbunden mit {net.ssid!r}")
            return True, "Verbunden"
        log(f"Verbinden fehlgeschlagen ({code}): {err}")
        if new_profile:
            for name in set(self.profiles().values()) - before:
                self._run(["con", "delete", "id", name])
                log(f"Profil {name!r} entfernt")
        if "Secrets were required" in err or "802-1x" in err or code == 4 and password is not None:
            return False, "Passwort falsch?"
        return False, "Fehler " + str(code)

    # Hotspot (eigenes WLAN): Dienst gmc800-hotspot mit hostapd, nicht NetworkManager
    def hotspot_active(self):
        r = subprocess.run(["systemctl", "is-active", "--quiet", HOTSPOT_UNIT])
        return r.returncode == 0

    def hotspot_info(self):
        """(SSID, Passwort) aus der hostapd-Konfiguration; (None, None), wenn sie fehlt."""
        values = {}
        try:
            with open(HOTSPOT_CONF, encoding="utf-8") as f:
                for line in f:
                    key, sep, value = line.strip().partition("=")
                    if sep and not key.startswith("#"):
                        values[key] = value
        except OSError:
            return None, None
        return values.get("ssid"), values.get("wpa_passphrase")

    def hotspot_on(self):
        if self.hotspot_info()[0] is None:
            log(f"Hotspot: {HOTSPOT_CONF} fehlt")
            return False, "Konfig fehlt"
        log("Hotspot ein")
        r = subprocess.run(["systemctl", "start", HOTSPOT_UNIT], capture_output=True, text=True)
        time.sleep(3)   # hostapd braucht etwas, bis der AP sendet
        if r.returncode != 0 or not self.hotspot_active():
            log(f"Hotspot fehlgeschlagen: {r.stderr.strip()}")
            return False, "Fehler"
        return True, "Hotspot an"

    def hotspot_off(self):
        log("Hotspot aus")
        subprocess.run(["systemctl", "stop", HOTSPOT_UNIT], capture_output=True)
        # NetworkManager übernimmt wlan0 wieder und verbindet selbst; kurz darauf warten.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            time.sleep(2)
            ssid, _ = self.status()
            if ssid:
                log(f"Wieder verbunden mit {ssid!r}")
                return True, "Verbunden"
        for net in [n for n in self.scan() if n.profile]:
            ok, text = self.connect(net)
            if ok:
                return ok, text
        log("Kein gespeichertes Netz in Reichweite")
        return False, "Kein WLAN"


class FakeNM:
    """NetworkManager-Attrappe für --sim --fake-nm."""

    def __init__(self):
        self.current = "Vodafone-FB6B"
        self.saved = {"Vodafone-FB6B": "netplan-wlan0-Vodafone-FB6B"}
        self.hotspot = False

    def watch(self, events):
        pass

    def status(self):
        if self.hotspot:
            return "gmc800bridge", "10.42.0.1"
        return (self.current, "192.168.0.11") if self.current else (None, None)

    def hotspot_active(self):
        return self.hotspot

    def hotspot_info(self):
        return "gmc800bridge", "k7mx3pqa9e"

    def hotspot_on(self):
        time.sleep(1)
        log("[Attrappe] Hotspot ein")
        self.hotspot = True
        return True, "Hotspot an"

    def hotspot_off(self):
        time.sleep(1)
        log("[Attrappe] Hotspot aus")
        self.hotspot = False
        return (True, "Verbunden") if self.current else (False, "Kein WLAN")

    def scan(self):
        time.sleep(0.5)
        nets = [Network("Vodafone-FB6B", 78, "WPA2"), Network("FRITZ!Box 7590 XY", 64, "WPA2 WPA3"),
                Network("Gäste-WLAN", 40, ""), Network("Ein sehr langer Netzwerkname", 22, "WPA2")]
        for n in nets:
            n.active = n.ssid == self.current and not self.hotspot
            n.profile = self.saved.get(n.ssid)
        return sorted(nets, key=lambda n: (not n.active, -n.signal))

    def connect(self, net, password=None):
        time.sleep(1)
        log(f"[Attrappe] verbinde {net.ssid!r} Passwort={password!r}")
        if password is not None and password != "aaaaaaab":
            return False, "Passwort falsch?"
        self.current = net.ssid
        self.saved[net.ssid] = net.ssid
        self.hotspot = False
        return True, "Verbunden"


# ---------------------------------------------------------------- WLAN-LED

class NetLed:
    """WLAN-LED mit Kernel-Trigger „netdev“: blinkt bei allen Paketen (rx und tx) oder nur bei
    gesendeten (rx aus). Empfangen werden auch ohne Datenabruf ständig Rundsendungen anderer
    Geräte (vor allem mDNS), deshalb blinkt die LED mit „alle“ fast immer. Die Wahl steht in
    LED_STATE und wird beim Start wieder gesetzt."""

    def __init__(self, name, state_file=LED_STATE):
        self.dir = os.path.join(LED_DIR, name)
        self.state_file = state_file

    def _trigger(self):
        try:
            with open(os.path.join(self.dir, "trigger")) as f:
                return next((t[1:-1] for t in f.read().split() if t.startswith("[")), None)
        except OSError:
            return None

    @property
    def available(self):
        # oneshot: ble-gmc hat sich die LED gerade für BLE-Verkehr geliehen
        return self._trigger() in ("netdev", "oneshot")

    def _saved(self):
        try:
            with open(self.state_file) as f:
                mode = f.read().strip()
            return mode if mode in (LED_ALL, LED_TX) else None
        except OSError:
            return None

    def mode(self):
        saved = self._saved()
        if saved:
            return saved
        try:
            with open(os.path.join(self.dir, "rx")) as f:
                return LED_ALL if f.read().strip() == "1" else LED_TX
        except OSError:
            return LED_ALL

    def set_mode(self, mode, save=True):
        if self._trigger() != "netdev":
            # ble-gmc gibt die LED nach dem BLE-Abruf zurück und setzt dabei rx aus LED_STATE
            log("WLAN-LED gerade von ble-gmc belegt: Wahl gilt danach")
            if save:
                self._save(mode)
            return True
        try:
            with open(os.path.join(self.dir, "rx"), "w") as f:
                f.write("1" if mode == LED_ALL else "0")
            with open(os.path.join(self.dir, "tx"), "w") as f:
                f.write("1")
        except OSError as e:
            log(f"WLAN-LED: {e}")
            return False
        log(f"WLAN-LED: {'alle Pakete' if mode == LED_ALL else 'nur gesendete Pakete'}")
        if save:
            self._save(mode)
        return True

    def _save(self, mode):
        try:
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            with open(self.state_file, "w") as f:
                f.write(mode + "\n")
        except OSError as e:
            log(f"WLAN-LED: Wahl nicht gespeichert: {e}")

    def restore(self):
        """Setzt die gespeicherte Wahl (nach dem Booten steht der Trigger wieder auf rx+tx)."""
        mode = self._saved()
        if mode is None or self._trigger() != "netdev":
            return
        try:
            with open(os.path.join(self.dir, "rx")) as f:
                current = LED_ALL if f.read().strip() == "1" else LED_TX
        except OSError:
            return
        if mode != current:
            self.set_mode(mode, save=False)


class FakeLed:
    """LED-Attrappe für --sim."""

    available = True

    def __init__(self):
        self._mode = LED_ALL

    def mode(self):
        return self._mode

    def set_mode(self, mode, save=True):
        log(f"[Attrappe] WLAN-LED: {mode}")
        self._mode = mode
        return True

    def restore(self):
        pass


# ---------------------------------------------------------------- Menü

def read_code(path=None):
    """Kopplungscode als (Zeile 1, Zeile 2), z. B. ("ABCD-EFGH", "JKMN-PQRS"); None, wenn keiner da ist."""
    try:
        with open(path or ARGS.code_file, encoding="ascii") as f:
            for line in f:
                if line.startswith("tickerling:"):
                    code = line.split(":", 1)[1].strip()
                    if len(code) == 16:
                        return code[0:4] + "-" + code[4:8], code[8:12] + "-" + code[12:16]
    except OSError:
        pass
    return None


def new_code():
    """Erzeugt mit gmc800-code einen neuen Code (startet stunnel neu); True bei Erfolg."""
    try:
        r = subprocess.run([CODE_TOOL, "--neu"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"Neuer Kopplungscode fehlgeschlagen: {e}")
        return False
    if r.returncode != 0:
        log(f"Neuer Kopplungscode fehlgeschlagen: {r.stderr.strip()}")
        return False
    log("Neuer Kopplungscode erzeugt")
    return True


def read_stand(path=STAND_FILE):
    """Info-Text als Wörterbuch (stand, version, datum); leer, wenn unbekannt."""
    try:
        with open(path, encoding="utf-8") as f:
            parts = f.readline().strip().split(";")
    except OSError:
        return {}
    return dict(p.split("=", 1) for p in parts[1:] if "=" in p)


def paired_count():
    """Zahl der gekoppelten Bluetooth-Geräte oder None, wenn gmc800-kopplung fehlt/scheitert."""
    try:
        r = subprocess.run([PAIR_TOOL, "--anzahl"], capture_output=True, text=True, timeout=15)
        return int(r.stdout.strip()) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def remove_pairings():
    """Löscht alle Bluetooth-Kopplungen; True bei Erfolg."""
    try:
        r = subprocess.run([PAIR_TOOL, "--loeschen"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"Kopplungen löschen fehlgeschlagen: {e}")
        return False
    log(r.stdout.strip() or r.stderr.strip())
    return r.returncode == 0


def listen_display(path, events):
    """Empfängt Meldungen von ble-gmc (Datagramme an `path`) und legt sie als PAIR-Ereignisse ab.
    Schreiben dürfen nur root und die Gruppe gmc800ble (ble-gmc); gibt es die Gruppe nicht (älteres
    Pi-Paket, ble-gmc als root), nur root. Schläft ohne Abfragen im recv."""
    import grp
    import socket
    try:
        gid = grp.getgrnam(DISPLAY_GROUP).gr_gid
    except KeyError:
        gid = None
    try:
        folder = os.path.dirname(path)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        if os.path.exists(path):
            os.unlink(path)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.bind(path)
        if gid is None:
            os.chmod(folder, 0o700)
        else:
            os.chown(path, 0, gid)
            os.chmod(path, 0o620)
            os.chown(folder, 0, gid)
            os.chmod(folder, 0o710)
    except OSError as e:
        log(f"Anzeige-Socket {path} nicht verfügbar: {e}")
        return

    def run():
        while True:
            try:
                text = sock.recv(256).decode("utf-8", "replace").strip()
            except OSError:
                return
            parts = text.split(" ", 2)
            if parts[0] == "code" and len(parts) >= 2 and parts[1].isdigit():
                events.put((PAIR, parts[1], parts[2] if len(parts) > 2 else ""))
            elif parts[0] == "ende":
                events.put((PAIR, None, None))
    threading.Thread(target=run, daemon=True).start()


class Idle(Exception):
    """Zu lange keine Taste: zurück nach oben, Bildschirmschoner zeigen."""


class Menu:
    def __init__(self, lcd, nm, events, cols, led=None):
        self.lcd, self.nm, self.events, self.cols = lcd, nm, events, cols
        self.led = led if led is not None and led.available else None
        self.last_key = time.monotonic()
        self.saver_timeout = SAVER_TIMEOUT

    # Hilfen
    def show(self, line1, line2="", cursor=None):
        self.lcd.show(line1, line2, cursor)

    def scrolled(self, text, started):
        """Laufschrift für Texte, die länger als eine Zeile sind."""
        if len(text) <= self.cols:
            return text
        loop = text + "   "
        steps = int((time.monotonic() - started) / SCROLL_STEP)
        pause = 4   # Schritte am Anfang stehen bleiben
        offset = max(0, steps % (len(loop) + pause) - pause)
        return (loop + loop)[offset:offset + self.cols]

    def key(self, timeout, net=False, idle=True):
        """Nächste Taste oder None nach `timeout`. Mit `net` kommt auch NET (NetworkManager-
        Änderung) zurück, sonst wird es verworfen. Mit `idle` löst eine Wartezeit über
        `saver_timeout` seit dem letzten Tastendruck Idle aus. Schläft ohne Abfragen."""
        deadline = time.monotonic() + timeout
        while True:
            now = time.monotonic()
            saver_at = self.last_key + self.saver_timeout
            if idle and now >= saver_at:
                raise Idle()
            rest = deadline - now
            if rest <= 0:
                return None
            if idle:
                rest = min(rest, saver_at - now)
            try:
                ev = self.events.get(timeout=rest)
            except queue.Empty:
                continue
            if ev == "ende":
                raise SystemExit(0)
            if ev == NET:
                if net:
                    return ev
                continue
            if isinstance(ev, tuple):
                if ev[0] == PAIR and ev[1] is not None:
                    self.pairing(ev[1], ev[2])
                    # Der Aufrufer zeichnet seinen Bildschirm neu; der Schoner endet.
                    return None if idle else PAIR
                continue
            self.last_key = time.monotonic()
            return ev

    def pairing(self, code, name):
        """Bluetooth-Kopplungscode über allem zeigen, bis die Kopplung endet, eine Taste
        gedrückt wird (die sonst nichts auslöst) oder PAIR_SHOW Sekunden vergehen."""
        log(f"Bluetooth-Kopplungscode angezeigt ({name or 'unbekanntes Gerät'})")
        self.lcd.backlight(True)
        deadline = time.monotonic() + PAIR_SHOW
        while True:
            self.show("Bluetooth-Code", f"{code[:3]} {code[3:]}".center(self.cols))
            rest = deadline - time.monotonic()
            if rest <= 0:
                break
            try:
                ev = self.events.get(timeout=rest)
            except queue.Empty:
                break
            if ev == "ende":
                raise SystemExit(0)
            if isinstance(ev, tuple) and ev[0] == PAIR:
                if ev[1] is None:
                    break
                code, name = ev[1], ev[2]
                deadline = time.monotonic() + PAIR_SHOW
            elif ev != NET:
                break
        self.last_key = time.monotonic()

    def flush(self):
        """Verwirft Tastendrücke, die während einer blockierenden nmcli-Abfrage kamen."""
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                return
            if ev == "ende":
                raise SystemExit(0)

    def message(self, line1, line2="", seconds=2.0):
        self.show(line1, line2)
        self.key(seconds)

    # Bildschirme
    def run(self):
        while True:
            try:
                self.status_screen()
                self.main_menu()
            except Idle:
                self.screensaver()

    def screensaver(self):
        """Wandernde IP-Adresse; endet mit dem nächsten Tastendruck (der sonst nichts auslöst)."""
        log("Bildschirmschoner an")
        self.lcd.backlight(False)
        ssid, ip = self.nm.status()
        next_poll = time.monotonic() + STATUS_REFRESH
        while True:
            text = (ip or "Kein WLAN")[:self.cols]
            row = random.randrange(2)
            col = random.randrange(self.cols - len(text) + 1)
            line = " " * col + text
            self.show(line if row == 0 else "", line if row == 1 else "")
            until = time.monotonic() + SAVER_STEP
            while True:
                rest = until - time.monotonic()
                if rest <= 0:
                    break
                ev = self.key(rest, net=True, idle=False)
                if ev == NET:
                    next_poll = min(next_poll, time.monotonic() + NET_SETTLE)
                elif ev is not None:
                    self.lcd.backlight(True)
                    log("Bildschirmschoner aus")
                    return
            if time.monotonic() >= next_poll:
                ssid, ip = self.nm.status()
                next_poll = time.monotonic() + STATUS_REFRESH

    def status_screen(self):
        started = time.monotonic()
        next_poll = 0.0
        ssid, ip = None, None
        while True:
            now = time.monotonic()
            if now >= next_poll:
                ssid, ip = self.nm.status()
                if ssid and self.nm.hotspot_active():
                    ssid = "AP " + ssid
                now = time.monotonic()
                next_poll = now + STATUS_REFRESH
            self.show(self.scrolled(ssid, started) if ssid else "Kein WLAN",
                      ip or ("Eingabe: Auswahl" if not ssid else "keine IP"))
            scrolling = ssid is not None and len(ssid) > self.cols
            ev = self.key(SCROLL_STEP if scrolling else next_poll - now, net=True)
            if ev == NET:
                next_poll = min(next_poll, time.monotonic() + NET_SETTLE)
            elif ev in (ENTER, ENTER_LONG):
                return

    def main_menu(self):
        """Erste Ebene: Hotspot, Kopplungscode, WLAN-LED, WLAN (Netzliste), Zurück. Lange Eingabe = zurück."""
        index = 0
        while True:
            items = ["hotspot", "code", "bluetooth"] + (["led"] if self.led else []) + ["wlan", "info", "zurück"]
            item = items[index]
            if item == "hotspot":
                if self.nm.hotspot_active():
                    _, psk = self.nm.hotspot_info()
                    line1, line2 = "Hotspot aus", "PW " + (psk or "")
                else:
                    line1, line2 = "Hotspot an", "eigenes WLAN"
            elif item == "code":
                line1, line2 = "Kopplungscode", "anzeigen" if read_code() else "nicht angelegt"
            elif item == "bluetooth":
                n = paired_count()
                line1 = "Bluetooth"
                line2 = "?" if n is None else "keine Kopplung" if n == 0 else f"{n} gekoppelt"
            elif item == "led":
                line1 = "WLAN-LED zeigt"
                line2 = "alle Pakete" if self.led.mode() == LED_ALL else "nur gesendete"
            elif item == "wlan":
                line1, line2 = "WLAN", "suchen/wählen"
            elif item == "info":
                line1, line2 = "Info", "Version"
            else:
                line1, line2 = "Zurück", ""
            self.show(line1, line2)
            ev = self.key(3600)
            if ev in (UP, DOWN):
                index = (index + (1 if ev == DOWN else -1)) % len(items)
            elif ev == ENTER_LONG:
                return
            elif ev == ENTER:
                if item == "hotspot":
                    if self.toggle_hotspot():
                        return
                elif item == "code":
                    self.show_code()
                elif item == "bluetooth":
                    self.unpair()
                elif item == "info":
                    self.show_info()
                elif item == "led":   # umschalten, Eintrag bleibt stehen
                    self.led.set_mode(LED_TX if self.led.mode() == LED_ALL else LED_ALL)
                elif item == "wlan":
                    if self.network_list():
                        return
                else:
                    return

    def show_code(self):
        """Kopplungscode zeigen. Eingabe = zurück, lange Eingabe = neuen Code erzeugen."""
        while True:
            code = read_code()
            if code is None:
                self.message("Kein Code", "setup.sh ble-gmc", 3.0)
                return
            self.show(("Code " + code[0])[:self.cols], ("     " + code[1])[:self.cols])
            ev = self.key(3600)
            if ev == ENTER:
                return
            if ev == ENTER_LONG:
                if not self.confirm("Neuer Code?"):
                    continue
                self.show("Neuer Code ...", "")
                ok = new_code()
                self.flush()
                if not ok:
                    self.message("Fehlgeschlagen", "siehe Journal", 3.0)
                    return

    def show_info(self):
        """Version der Brücke, z. B. „gmc800bridge“ / „1.0.0 2026-11-28“. Taste = zurück."""
        stand = read_stand()
        line1 = "gmc800bridge"
        if stand.get("version", "unbekannt") == "unbekannt":
            line2 = "Version unbekannt"
        else:
            line2 = f"{stand['version']} {stand.get('datum', '')}".strip()
        self.show(line1[:self.cols], line2[:self.cols])
        self.key(3600)

    def unpair(self):
        """Alle Bluetooth-Kopplungen löschen (nach Rückfrage)."""
        n = paired_count()
        if n is None:
            self.message("Bluetooth", "nicht verfügbar", 3.0)
            return
        if n == 0:
            self.message("Keine Geräte", "gekoppelt", 2.0)
            return
        if not self.confirm("Alle entkoppeln?"):
            return
        self.show("Entkoppeln ...", "")
        ok = remove_pairings()
        self.flush()
        if not ok:
            self.message("Fehlgeschlagen", "siehe Journal", 3.0)
            return
        self.message("Entkoppelt.", "Am Telefon auch", 3.0)
        self.message("Brücke dort", "ignorieren", 3.0)

    def network_list(self):
        """Netzliste mit „Neu suchen“ und „Zurück“. True = verbunden (zurück zur Statusanzeige),
        False = zurück ins Menü."""
        self.show("Suche WLAN ...", "")
        nets = self.nm.scan()
        self.flush()
        index, started = 0, time.monotonic()
        while True:
            rescan = len(nets)
            back = rescan + 1
            count = back + 1
            if index < len(nets):
                n = nets[index]
                mark = "*" if n.active else ("+" if n.profile else " ")
                lock = "" if n.open else " gesch."
                line1 = self.scrolled(n.ssid, started)
                line2 = f"{mark}{n.signal:3d}%{lock}"[:self.cols]
                pos = f"{index + 1}/{len(nets)}"
                line2 = line2.ljust(self.cols - len(pos)) + pos
            elif index == rescan:
                line1, line2 = "Neu suchen", f"({len(nets)} Netze)"
            else:
                line1, line2 = "Zurück", ""
            self.show(line1, line2)
            scrolling = index < len(nets) and len(nets[index].ssid) > self.cols
            ev = self.key(SCROLL_STEP if scrolling else 3600)
            if ev is None:
                continue
            if ev in (UP, DOWN):
                index = (index + (1 if ev == DOWN else -1)) % count
                started = time.monotonic()
            elif ev == ENTER_LONG:
                return False
            elif ev == ENTER:
                if index == rescan:
                    self.show("Suche WLAN ...", "")
                    nets, index = self.nm.scan(), 0
                    self.flush()
                    started = time.monotonic()
                elif index == back:
                    return False
                elif self.choose(nets[index]):
                    return True

    def toggle_hotspot(self):
        """Schaltet den Hotspot um; True = zurück zur Statusanzeige."""
        if self.nm.hotspot_active():
            self.show("Hotspot aus ...", "suche WLAN")
            ok, text = self.nm.hotspot_off()
            self.flush()
            _, ip = self.nm.status()
            self.message(text, ip or "", 3.0)
            return True
        self.show("Hotspot an ...", "")
        ok, text = self.nm.hotspot_on()
        self.flush()
        if not ok:
            self.message("Kein Hotspot", text, 3.0)
            return False
        ssid, psk = self.nm.hotspot_info()
        self.message(ssid or "Hotspot", "PW " + (psk or ""), 8.0)
        return True

    def choose(self, net):
        """True, wenn verbunden (zurück zur Statusanzeige)."""
        if net.active:
            self.message(net.ssid, "schon verbunden")
            return True
        password = None
        if net.profile:
            ok, text = self.connecting(net, None)
            if ok:
                return True
            if not self.confirm("Passwort neu?"):
                return False
        elif net.open:
            ok, _ = self.connecting(net, None)
            return ok
        while True:
            password = self.enter_password(net.ssid)
            if password is None:
                return False
            ok, _ = self.connecting(net, password)
            if ok:
                return True
            if not self.confirm("Nochmal?"):
                return False

    def connecting(self, net, password):
        self.show("Verbinde ...", net.ssid)
        ok, text = self.nm.connect(net, password)
        self.flush()
        if ok:
            _, ip = self.nm.status()
            self.message(text, ip or "", 3.0)
        else:
            self.message("Nicht verbunden", text, 3.0)
        return ok, text

    def confirm(self, question):
        choice = 0   # 0 = Ja
        while True:
            self.show(question, "> Ja    Nein" if choice == 0 else "  Ja  > Nein")
            ev = self.key(3600)
            if ev == ENTER_LONG:
                return False
            if ev in (UP, DOWN):
                choice = 1 - choice
            elif ev == ENTER:
                return choice == 0

    def enter_password(self, ssid):
        """Zeichenweise Eingabe; None bei Abbruch."""
        items = [DONE, DELETE] + list(PASSWORD_CHARS) + [CANCEL]
        self.message("Passwort für", ssid[:self.cols], 1.5)
        self.message("Lang Eingabe", "= Fertig", 1.5)
        text = ""
        index = items.index("a")
        while True:
            item = items[index]
            special = len(item) > 1
            shown = text + (" " if special else item)
            width = self.cols - 1
            visible = shown[-width:] if len(shown) > width else shown
            cursor = len(visible) - 1
            label = item if special else "[Leerz.]" if item == " " else f"[{item}]"
            count = str(len(text))
            line2 = label.ljust(self.cols - len(count)) + count
            self.show(visible, line2[:self.cols], cursor)
            ev = self.key(3600)
            if ev in (UP, DOWN):
                index = (index + (1 if ev == DOWN else -1)) % len(items)
            elif ev == ENTER_LONG or (ev == ENTER and item == DONE):
                if len(text) < 8:
                    self.message("Mind. 8 Zeichen", f"bisher {len(text)}", 1.5)
                    continue
                self.lcd.show("", "", None)
                return text
            elif ev == ENTER:
                if item == DELETE:
                    text = text[:-1]
                elif item == CANCEL:
                    self.lcd.show("", "", None)
                    return None
                else:
                    text += item


def main():
    global ARGS
    p = argparse.ArgumentParser(description="WLAN-Auswahl mit LCD und drei Tasten")
    p.add_argument("--lcd-pins", default="25,24,23,22,27,18",
                   help="BCM-GPIOs für RS,E,D4,D5,D6,D7")
    p.add_argument("--light-pin", type=int, help="BCM-GPIO für das Hintergrundlicht (über Transistor)")
    p.add_argument("--cols", type=int, default=16)
    p.add_argument("--keys", default="5,6,13", help="BCM-GPIOs für auf,ab,Eingabe")
    p.add_argument("--ifname", default="wlan0")
    p.add_argument("--led", default="wlan",
                   help="Name der WLAN-LED unter /sys/class/leds (Trigger netdev); leer = kein Menüeintrag")
    p.add_argument("--saver", type=float, default=SAVER_TIMEOUT,
                   help="Sekunden ohne Taste bis zum Bildschirmschoner (Standard 120)")
    p.add_argument("--code-file", default=CODE_FILE,
                   help="Datei mit dem Kopplungscode (Zeile tickerling:<Code>)")
    p.add_argument("--display-socket", default=DISPLAY_SOCKET,
                   help="Datagramm-Socket für Meldungen von ble-gmc (Bluetooth-Kopplungscode); leer = aus")
    p.add_argument("--sim", action="store_true", help="Anzeige und Tasten im Terminal")
    p.add_argument("--fake-nm", action="store_true", help="NetworkManager-Attrappe")
    ARGS = p.parse_args()

    events = queue.Queue()
    if ARGS.sim:
        lcd = TerminalLcd(ARGS.cols)
        keys = TerminalKeys(events)
    else:
        pins = [int(x) for x in ARGS.keys.split(",")]
        lcd_pins = [int(x) for x in ARGS.lcd_pins.split(",")]
        if len(pins) != 3:
            p.error("--keys braucht drei GPIO-Nummern")
        if len(lcd_pins) != 6:
            p.error("--lcd-pins braucht sechs GPIO-Nummern (RS,E,D4,D5,D6,D7)")
        used = pins + lcd_pins + ([ARGS.light_pin] if ARGS.light_pin is not None else [])
        if len(set(used)) != len(used):
            p.error("GPIO doppelt vergeben")
        lcd = Lcd(lcd_pins, ARGS.cols, ARGS.light_pin)
        keys = Keys(pins, events)
    nm = FakeNM() if ARGS.fake_nm else NM(ARGS.ifname)
    nm.watch(events)
    if ARGS.display_socket:
        listen_display(ARGS.display_socket, events)
    led = FakeLed() if ARGS.sim else NetLed(ARGS.led) if ARGS.led else None
    if led is not None:
        led.restore()
    log(f"wlan-menu gestartet ({'Terminal' if ARGS.sim else 'LCD ' + ARGS.lcd_pins + ', Tasten ' + ARGS.keys})")
    keys.start()

    def on_term(signum, frame):
        # Nicht direkt abbrechen: Die Hauptschleife könnte gerade ein Byte ans LCD schicken
        # (4-Bit-Modus käme aus dem Takt) oder das Lock der Warteschlange halten. Ein kurzer
        # Thread legt „ende“ ab; Menu.key beendet dann geordnet mit SystemExit.
        threading.Thread(target=events.put, args=("ende",), daemon=True).start()
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGHUP, on_term)
    try:
        menu = Menu(lcd, nm, events, ARGS.cols, led)
        menu.saver_timeout = ARGS.saver
        menu.run()
    except (SystemExit, KeyboardInterrupt):
        pass
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        log("wlan-menu beendet")
        try:
            lcd.show("", "", None)
            lcd.backlight(False)
        except Exception:
            pass


ARGS = None

if __name__ == "__main__":
    main()
