#!/usr/bin/env python3
"""BLE-Brücke für den GMC-800 am Pi "gmc800bridge": Nordic UART Service (NUS) <-> USB-Seriell.

- RX (6E400002, write / write-without-response): Bytes gehen unverändert an den GMC-800.
- TX (6E400003, notify): Antworten des GMC-800, in Stücken von höchstens MTU - 3 Bytes.

Die serielle Schnittstelle wird beim ersten Schreiben geöffnet und bei Notify aus, beim
Trennen oder nach 15 s ohne Schreiben wieder freigegeben.
In der Zwischenzeit kann ser2net sie benutzen.

Sperre: Es darf immer nur ein Client mit dem GMC-800 sprechen, sonst vermischen sich die
Antworten. Darum
- bedient die Brücke nur das Bluetooth-Gerät, das zuerst schreibt („Besitzer“, siehe Lock);
  Schreibzugriffe anderer Geräte werden abgelehnt (org.bluez.Error.NotPermitted);
- ebenso, wenn der GMC-800 gerade über ser2net (WLAN) belegt ist (pyserial öffnet exklusiv,
  ser2net ebenso – sie sperren sich gegenseitig).

WLAN-LED: Solange ein Bluetooth-Gerät Besitzer ist, leiht sich die Brücke die LED „wlan“
(GPIO17, sonst Trigger netdev auf wlan0) und lässt sie bei jedem Datenpaket zum oder vom
GMC-800 kurz ausgehen (Trigger oneshot, invertiert: an wie bei bestehender WLAN-Verbindung).
Danach bekommt netdev die LED zurück, mit rx wie im wlan-menu gewählt (/var/lib/wlan-menu/led).
Eine LED kann nur einen Trigger haben; WLAN- und BLE-Abruf kommen sich nicht in die Quere,
weil ser2net und die Brücke den GMC-800 ohnehin nicht gleichzeitig öffnen können.

Kopplung: Alle Merkmale verlangen eine verschlüsselte, authentifizierte
Verbindung mit LE Secure Connections („secure-*“). iOS und macOS zeigen beim ersten Zugriff
selbst den Kopplungsdialog. Die Brücke meldet sich bei BlueZ als Agent mit der Fähigkeit
„DisplayOnly“: Den sechsstelligen Code zeigt das Display (wlan-menu, über das Datagramm-Socket
/run/wlan-menu/anzeige.sock); im Telefon wird er eingetippt. Ohne passenden Code kommt keine
Kopplung zustande, und ohne Kopplung lässt BlueZ weder Lesen, Schreiben noch Notify zu.
Kopplungen „Just Works“ (ohne Code) lehnt der Agent ab. Gekoppelte Geräte anzeigen und löschen:
gmc800-kopplung bzw. Display-Menü „Bluetooth“. --ohne-kopplung schaltet das ab (nur für Tests).

Aufruf: ble-gmc [--device /dev/gmc800] [--baud 115200] [--led wlan] [--ohne-kopplung] [--verbose]
Benötigt: python3-dbus, python3-gi, python3-serial. Läuft als Benutzer gmc800ble (ble-gmc.service):
GMC-800 über die Gruppe dialout, WLAN-LED über die udev-Regel in 99-gmc800.rules.
"""
import argparse
import os
import sys
import time

import dbus
import dbus.exceptions
import dbus.mainloop.glib
import dbus.service
import serial
from gi.repository import GLib

BLUEZ = "org.bluez"
OM_IFACE = "org.freedesktop.DBus.ObjectManager"
PROP_IFACE = "org.freedesktop.DBus.Properties"
GATT_MGR = "org.bluez.GattManager1"
ADV_MGR = "org.bluez.LEAdvertisingManager1"
SVC_IFACE = "org.bluez.GattService1"
CHR_IFACE = "org.bluez.GattCharacteristic1"
DEV_IFACE = "org.bluez.Device1"
ADV_IFACE = "org.bluez.LEAdvertisement1"
AGENT_IFACE = "org.bluez.Agent1"
AGENT_MGR = "org.bluez.AgentManager1"
ADAPTER_IFACE = "org.bluez.Adapter1"

NUS_SVC = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
# Eigene Erweiterung: Lesen meldet das Gerät als Besitzer an. Antwort "OK" oder "BELEGT: …".
# Leseantworten gehen nur an den Fragenden (Notify dagegen an alle), und anders als Fehler auf
# Schreibzugriffe kommen sie bei macOS verlässlich an.
CLAIM = "6e400004-b5a3-f393-e0a9-e50e24dcca9e"
# Eigene Erweiterung: Info-Text der Brücke (von setup.sh nach STAND_FILE geschrieben), z. B.
# "tickerling-pi;stand=2;version=1.0.0;datum=…". Das Format bleibt wegen älterer Tickerling-Versionen
# (vor Ende November 2026), die es auswerten und bei einem Stand unter 2 warnen.
INFO = "6e400005-b5a3-f393-e0a9-e50e24dcca9e"
STAND_FILE = "/usr/local/share/gmc800bridge/info"

DISPLAY_SOCKET = "/run/wlan-menu/anzeige.sock"   # wlan-menu zeigt dort gemeldete Kopplungscodes
PAIRING_TIMEOUT = 40                   # s; SMP bricht nach 30 s ohne Antwort ohnehin ab

LED_DIR = "/sys/class/leds"
LED_STATE = "/var/lib/wlan-menu/led"   # Wahl im wlan-menu: "alle" (rx an) oder "gesendet"
LED_BLINK_MS = 50                      # wie interval des netdev-Triggers
LED_MIN_GAP = 0.1                      # s; häufigere Pakete lösen kein weiteres Blinken aus

ARGS = None


def log(text):
    print(text, flush=True)


def short(data, limit=24):
    """Kurzform für das Protokoll: Text, wenn druckbar, sonst Hex."""
    head = data[:limit]
    if all(32 <= b < 127 for b in head):
        text = head.decode()
    else:
        text = head.hex(" ")
    return text + ("…" if len(data) > limit else "")


class InvalidArgs(dbus.exceptions.DBusException):
    _dbus_error_name = "org.freedesktop.DBus.Error.InvalidArgs"


class NotPermitted(dbus.exceptions.DBusException):
    _dbus_error_name = "org.bluez.Error.NotPermitted"


class Rejected(dbus.exceptions.DBusException):
    _dbus_error_name = "org.bluez.Error.Rejected"


class Display:
    """Meldet dem wlan-menu (LCD) einen Kopplungscode bzw. das Ende der Kopplung.

    Datagramme an DISPLAY_SOCKET: "code <6 Ziffern> <Gerätename>" und "ende". Läuft das
    wlan-menu nicht, steht der Code nur im Journal (journalctl -u ble-gmc -f).
    """

    def __init__(self, path=DISPLAY_SOCKET):
        import socket
        self.path = path
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)

    def send(self, text):
        try:
            self.sock.sendto(text.encode()[:200], self.path)
            return True
        except OSError as e:
            log(f"Display nicht erreichbar ({self.path}: {e.strerror or e})")
            return False


class PairingAgent(dbus.service.Object):
    """BlueZ-Agent mit der Fähigkeit DisplayOnly: zeigt den Code, den das Telefon eingeben muss.

    Bei LE Secure Connections mit einem Telefon (KeyboardDisplay) ergibt das „Passkey Entry“:
    BlueZ erzeugt einen zufälligen sechsstelligen Code und ruft DisplayPasskey auf (mit
    `entered` auch mehrmals, während getippt wird). Alle Anfragen, die ohne Code auskommen
    würden (Just Works, Autorisierung), werden abgelehnt.
    """

    def __init__(self, bus, display):
        self.path = "/at/remitz/gmc800bridge/agent"
        self.bus, self.display = bus, display
        self.device = None          # Gerät, für das gerade ein Code angezeigt wird
        self.code = None
        self.timer = None
        super().__init__(bus, self.path)

    def alias(self, device):
        try:
            obj = self.bus.get_object(BLUEZ, device)
            return str(dbus.Interface(obj, PROP_IFACE).Get(DEV_IFACE, "Alias", timeout=2))
        except dbus.exceptions.DBusException:
            return Lock.name(device)

    def show(self, device, code):
        if self.device == str(device) and self.code == code:
            return                   # Wiederholung (Tastendruck am Telefon gemeldet)
        self.device, self.code = str(device), code
        name = self.alias(device)
        log(f"Kopplung mit {name} ({Lock.name(device)}): Code {code[:3]} {code[3:]}")
        self.display.send(f"code {code} {name}")
        if self.timer is not None:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add_seconds(PAIRING_TIMEOUT, self._timeout)

    def finished(self, device, reason):
        """Kopplung beendet (gekoppelt, getrennt, abgebrochen): Code vom Display nehmen."""
        if self.device is None or (device is not None and str(device) != self.device):
            return
        log(f"Kopplung mit {Lock.name(self.device)} {reason}")
        self.device = self.code = None
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        self.display.send("ende")

    def _timeout(self):
        self.timer = None
        self.finished(None, "ohne Ergebnis beendet (Zeit abgelaufen)")
        return False

    @dbus.service.method(AGENT_IFACE)
    def Release(self):
        log("Agent von BlueZ freigegeben")

    @dbus.service.method(AGENT_IFACE, in_signature="ouq")
    def DisplayPasskey(self, device, passkey, entered):
        self.show(device, f"{int(passkey):06d}")

    @dbus.service.method(AGENT_IFACE, in_signature="os")
    def DisplayPinCode(self, device, pincode):
        self.show(device, str(pincode))

    @dbus.service.method(AGENT_IFACE, in_signature="o", out_signature="s")
    def RequestPinCode(self, device):
        log(f"PIN-Anfrage von {Lock.name(device)} abgelehnt")
        raise Rejected("Kopplung nur mit Code vom Display")

    @dbus.service.method(AGENT_IFACE, in_signature="o", out_signature="u")
    def RequestPasskey(self, device):
        log(f"Code-Anfrage von {Lock.name(device)} abgelehnt")
        raise Rejected("Kopplung nur mit Code vom Display")

    @dbus.service.method(AGENT_IFACE, in_signature="ou")
    def RequestConfirmation(self, device, passkey):
        log(f"Bestätigungsanfrage von {Lock.name(device)} abgelehnt")
        raise Rejected("Kopplung nur mit Code vom Display")

    @dbus.service.method(AGENT_IFACE, in_signature="o")
    def RequestAuthorization(self, device):
        log(f"Kopplung ohne Code (Just Works) von {Lock.name(device)} abgelehnt")
        raise Rejected("Kopplung nur mit Code vom Display")

    @dbus.service.method(AGENT_IFACE, in_signature="os")
    def AuthorizeService(self, device, uuid):
        log(f"Dienst {uuid} für {Lock.name(device)} abgelehnt")
        raise Rejected("nicht vorgesehen")

    @dbus.service.method(AGENT_IFACE)
    def Cancel(self):
        self.finished(None, "abgebrochen")


class Led:
    """Leiht sich die WLAN-LED (Trigger netdev), solange ein Bluetooth-Gerät Besitzer ist.

    `take` merkt sich die netdev-Einstellungen und schaltet auf oneshot (invertiert: LED an,
    `blink` lässt sie kurz ausgehen – so wie netdev mit link=1). `give_back` stellt netdev
    wieder her; rx kommt aus der Wahl im wlan-menu, falls sie dort gespeichert ist. Steht
    beim Start noch oneshot (Brücke abgestürzt), wird netdev mit Standardwerten zurückgesetzt.
    Hat die LED einen anderen Trigger (z. B. none), bleibt sie unangetastet.
    """

    NETDEV = ("device_name", "link", "tx", "rx", "interval")   # Reihenfolge beim Setzen
    DEFAULTS = {"device_name": "wlan0", "link": "1", "tx": "1", "rx": "1", "interval": str(LED_BLINK_MS)}

    def __init__(self, name):
        self.dir = os.path.join(LED_DIR, name) if name else None
        self.saved = None        # netdev-Einstellungen, solange die LED geliehen ist
        self.last = 0.0
        if self.trigger() == "oneshot":
            log("WLAN-LED stand noch auf oneshot: netdev wiederhergestellt")
            self.saved = dict(self.DEFAULTS)
            self.give_back()

    def _read(self, attr):
        try:
            with open(os.path.join(self.dir, attr)) as f:
                return f.read().strip()
        except OSError:
            return None

    def _write(self, attr, value):
        # Nach einem Triggerwechsel legt der Kernel die Dateien neu an (root, 0644); die udev-Regel
        # gibt sie kurz darauf der Gruppe gmc800ble. Bis dahin kurz warten statt aufgeben.
        for versuch in range(20):
            try:
                with open(os.path.join(self.dir, attr), "w") as f:
                    f.write(str(value))
                return True
            except (PermissionError, FileNotFoundError) as e:
                if versuch < 19:
                    time.sleep(0.05)
                    continue
                log(f"WLAN-LED {attr}={value}: {e}")
            except OSError as e:
                log(f"WLAN-LED {attr}={value}: {e}")
            return False

    def trigger(self):
        """Aktiver Trigger (in eckigen Klammern) oder None, wenn es die LED nicht gibt."""
        if self.dir is None:
            return None
        text = self._read("trigger")
        if text is None:
            return None
        return next((t[1:-1] for t in text.split() if t.startswith("[")), None)

    def take(self):
        if self.saved is not None or self.trigger() != "netdev":
            return
        saved = {a: self._read(a) for a in self.NETDEV}
        if None in saved.values():
            return
        if not self._write("trigger", "oneshot"):
            return
        self.saved = saved
        for attr, value in (("invert", 1), ("delay_on", LED_BLINK_MS), ("delay_off", LED_BLINK_MS)):
            self._write(attr, value)
        log("WLAN-LED zeigt BLE-Datenverkehr")

    def blink(self):
        if self.saved is None:
            return
        now = time.monotonic()
        if now - self.last >= LED_MIN_GAP:
            self.last = now
            self._write("shot", 1)

    def give_back(self):
        if self.saved is None:
            return
        saved, self.saved = self.saved, None
        if self.trigger() != "oneshot":
            return               # jemand anderes hat die LED inzwischen umgestellt
        try:
            with open(LED_STATE) as f:
                saved["rx"] = "0" if f.read().strip() == "gesendet" else "1"
        except OSError:
            pass
        if self._write("trigger", "netdev"):
            for attr in self.NETDEV:
                self._write(attr, saved[attr])
            log("WLAN-LED zeigt wieder WLAN" + (" (nur gesendete)" if saved["rx"] == "0" else ""))


class Lock:
    """Wer gerade mit dem GMC-800 spricht: das Bluetooth-Gerät, das zuerst schreibt („Besitzer“).

    Fremde Geräte werden nicht getrennt (iOS lässt sich so nicht zuverlässig trennen), sondern
    ihre Schreibzugriffe mit org.bluez.Error.NotPermitted abgelehnt; die App schreibt bis zur
    ersten Antwort mit Bestätigung und meldet dann „belegt“. Frei wird der GMC-800 bei
    „Notify aus“, beim Trennen des Besitzers oder nach IDLE Sekunden ohne Schreiben (macOS hält
    die Verbindung nach dem Schließen der App noch ~30 s offen).
    """

    IDLE = 15

    def __init__(self, gmc, led):
        self.gmc = gmc
        self.led = led
        self.owner = None           # D-Bus-Pfad des Geräts, z. B. /org/bluez/hci0/dev_AA_BB_…
        self.last = 0.0
        GLib.timeout_add_seconds(5, self._check_idle)

    @staticmethod
    def name(path):
        return str(path).rsplit("/", 1)[-1].replace("dev_", "").replace("_", ":")

    def acquire(self, path):
        """Lässt `path` schreiben, wenn es Besitzer ist oder werden kann; sonst NotPermitted."""
        path = str(path) if path is not None else "?"    # BlueZ vor 5.46 nennt kein Gerät
        now = time.monotonic()
        if self.owner is not None and self.owner != path:
            if now - self.last < self.IDLE:
                log(f"Schreiben von {self.name(path)} abgelehnt: belegt durch {self.name(self.owner)}")
                raise NotPermitted("GMC-800 wird von einem anderen Gerät benutzt")
            log(f"Besitzer {self.name(self.owner)} seit {now - self.last:.0f} s inaktiv")
            self.release("übergeben")
        if not self.gmc.open():
            raise NotPermitted("GMC-800 belegt (ser2net/WLAN) oder nicht angeschlossen")
        if self.owner != path:
            self.owner = path
            log(f"Besitzer: {self.name(path)}")
            self.led.take()
        self.last = now

    def release(self, reason):
        if self.owner is not None:
            log(f"Besitzer {self.name(self.owner)} frei ({reason})")
        self.owner = None
        self.gmc.close()
        self.led.give_back()

    def disconnected(self, path):
        if self.owner is not None and str(path) == self.owner:
            self.release("getrennt")

    def _check_idle(self):
        if self.owner is not None and time.monotonic() - self.last >= self.IDLE:
            self.release(f"{self.IDLE} s ohne Schreiben")
        return True


class Gmc:
    """Serielle Verbindung zum GMC-800; liest per GLib-Watch und reicht Daten an `on_data`."""

    def __init__(self, devices, baud, on_data):
        self.devices, self.baud, self.on_data = devices, baud, on_data
        self.device = devices[0]
        self.port = None
        self.watch = None
        self.rx_total = 0

    def open(self):
        """Öffnet das erste vorhandene Gerät aus `devices` (echtes Gerät vor der Attrappe)."""
        if self.port is not None:
            return True
        present = [d for d in self.devices if os.path.exists(d)]
        if not present:
            log(f"GMC-800 nicht verfügbar: keins von {', '.join(self.devices)} vorhanden")
            return False
        self.device = present[0]
        try:
            port = serial.Serial(self.device, self.baud, timeout=0, exclusive=True)
        except (serial.SerialException, OSError) as e:
            log(f"GMC-800 nicht verfügbar ({self.device}): {e}")
            return False
        # Wie pyserial/pygmc: DTR und RTS setzen (der STM32-Port sendet sonst nicht).
        try:
            port.dtr = True
            port.rts = True
        except (serial.SerialException, OSError):
            pass  # z. B. Pseudo-Terminal der Attrappe
        port.reset_input_buffer()
        self.port = port
        self.rx_total = 0
        self.watch = GLib.io_add_watch(port.fileno(), GLib.PRIORITY_HIGH,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._readable)
        log(f"GMC-800 geöffnet: {self.device} ({self.baud} Baud)")
        return True

    def close(self, reason="freigegeben"):
        if self.port is None:
            return
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        try:
            self.port.close()
        except Exception:
            pass
        self.port = None
        log(f"GMC-800 {reason} ({self.rx_total} Bytes empfangen)")

    def write(self, data):
        if not self.open():
            return
        try:
            self.port.write(data)
        except (serial.SerialException, OSError) as e:
            log(f"Schreiben an GMC-800 fehlgeschlagen: {e}")
            self.close("getrennt")

    def _readable(self, fd, condition):
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            self.watch = None
            self.close("getrennt (USB abgezogen?)")
            return False
        try:
            data = self.port.read(self.port.in_waiting or 1)
        except (serial.SerialException, OSError) as e:
            log(f"Lesen vom GMC-800 fehlgeschlagen: {e}")
            self.watch = None
            self.close("getrennt")
            return False
        if data:
            self.rx_total += len(data)
            self.on_data(data)
        return True


class Application(dbus.service.Object):
    def __init__(self, bus):
        self.path = "/at/remitz/gmc800bridge"
        self.services = []
        super().__init__(bus, self.path)

    @dbus.service.method(OM_IFACE, out_signature="a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        out = {}
        for s in self.services:
            out[s.path] = s.props()
            for c in s.chars:
                out[c.path] = c.props()
        return out


class Service(dbus.service.Object):
    def __init__(self, bus, path, uuid):
        self.path, self.uuid, self.chars = path, uuid, []
        super().__init__(bus, path)

    def props(self):
        return {SVC_IFACE: {
            "UUID": self.uuid,
            "Primary": True,
            "Characteristics": dbus.Array([c.path for c in self.chars], signature="o"),
        }}


def flags(plain):
    """GATT-Flags: mit Kopplung „secure-*“ (verschlüsselt, authentifiziert, LE Secure Connections)
    für Lesen, Schreiben und Notify. Schreiben ohne Antwort hat kein eigenes Flag; BlueZ prüft
    dafür dieselbe Berechtigung wie für Schreiben und verwirft unberechtigte Pakete."""
    if ARGS.ohne_kopplung:
        return plain
    secure = {"read": "secure-read", "write": "secure-write", "notify": "secure-notify"}
    return [secure.get(f, f) for f in plain]


class Characteristic(dbus.service.Object):
    def __init__(self, bus, path, uuid, flags, service):
        self.path, self.uuid, self.flags, self.service = path, uuid, flags, service
        super().__init__(bus, path)

    def props(self):
        return {CHR_IFACE: {
            "Service": dbus.ObjectPath(self.service.path),
            "UUID": self.uuid,
            "Flags": self.flags,
        }}

    @dbus.service.method(PROP_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, iface):
        if iface != CHR_IFACE:
            raise InvalidArgs()
        return self.props()[CHR_IFACE]


class TxChar(Characteristic):
    def __init__(self, bus, path, service):
        super().__init__(bus, path, NUS_TX, flags(["notify"]), service)
        self.notifying = False
        self.mtu = 23
        self.gmc = None
        self.lock = None
        self.agent = None

    @dbus.service.method(CHR_IFACE)
    def StartNotify(self):
        self.notifying = True
        log("Notify an")
        if self.agent is not None:
            # Notify verlangt eine gekoppelte Verbindung: Eine laufende Kopplung ist gelungen.
            self.agent.finished(None, "erfolgreich")

    @dbus.service.method(CHR_IFACE)
    def StopNotify(self):
        self.notifying = False
        log("Notify aus")
        self.lock.release("Notify aus")

    @dbus.service.signal(PROP_IFACE, signature="sa{sv}as")
    def PropertiesChanged(self, iface, changed, invalidated):
        pass

    def send(self, data):
        """Leitet Daten vom GMC-800 weiter, in Stücken von höchstens MTU - 3 Bytes."""
        if not self.notifying:
            log(f"verworfen (Notify aus): {len(data)} B")
            return
        self.lock.led.blink()
        size = max(20, self.mtu - 3)
        for start in range(0, len(data), size):
            chunk = data[start:start + size]
            self.PropertiesChanged(CHR_IFACE, {"Value": dbus.Array(chunk, signature="y")}, [])
        if ARGS.verbose:
            log(f"  -> {len(data)} B: {short(data)}")


class ClaimChar(Characteristic):
    def __init__(self, bus, path, service, lock):
        super().__init__(bus, path, CLAIM, flags(["read"]), service)
        self.lock = lock

    @dbus.service.method(CHR_IFACE, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        device = options.get("device")
        try:
            self.lock.acquire(device)
            answer = "OK"
        except NotPermitted as e:
            answer = f"BELEGT: {e.get_dbus_message()}"
        log(f"Anmeldung {Lock.name(device) if device else '?'}: {answer}")
        return dbus.Array(answer.encode(), signature="y")


class InfoChar(Characteristic):
    def __init__(self, bus, path, service):
        super().__init__(bus, path, INFO, flags(["read"]), service)

    @dbus.service.method(CHR_IFACE, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        try:
            with open(STAND_FILE, encoding="utf-8") as f:
                text = f.readline().strip()
        except OSError:
            text = "tickerling-pi;stand=2;version=unbekannt"
        return dbus.Array(text.encode()[:180], signature="y")


class RxChar(Characteristic):
    def __init__(self, bus, path, service, tx):
        super().__init__(bus, path, NUS_RX, flags(["write", "write-without-response"]), service)
        self.tx = tx
        self.lock = None
        self.spir_count = 0

    @dbus.service.method(CHR_IFACE, in_signature="aya{sv}")
    def WriteValue(self, value, options):
        data = bytes(value)
        self.lock.acquire(options.get("device"))
        # BlueZ (ab 5.62) übergibt die ausgehandelte ATT-MTU der Verbindung.
        if "mtu" in options:
            self.tx.mtu = int(options["mtu"])
        if data.startswith(b"<SPIR"):
            # History-Seiten: nicht jede einzelne protokollieren
            self.spir_count += 1
            if ARGS.verbose or self.spir_count <= 3 or self.spir_count % 100 == 0:
                log(f"<- SPIR Nr. {self.spir_count} (MTU {self.tx.mtu})")
        else:
            log(f"<- {short(data)} (MTU {self.tx.mtu})")
        self.lock.led.blink()
        self.tx.gmc.write(data)


class Advertisement(dbus.service.Object):
    def __init__(self, bus):
        self.path = "/at/remitz/gmc800bridge/adv0"
        super().__init__(bus, self.path)

    @dbus.service.method(PROP_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, iface):
        if iface != ADV_IFACE:
            raise InvalidArgs()
        return {
            "Type": "peripheral",
            "ServiceUUIDs": dbus.Array([NUS_SVC], signature="s"),
            "LocalName": "gmc800bridge",
        }

    @dbus.service.method(ADV_IFACE)
    def Release(self):
        pass


def main():
    global ARGS
    parser = argparse.ArgumentParser(description="BLE-Brücke (NUS) zum GMC-800")
    parser.add_argument("--device", action="append",
                        help="serielles Gerät; mehrfach angeben = in dieser Reihenfolge versuchen "
                             "(Standard: /dev/gmc800)")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--led", default="wlan",
                        help="LED unter /sys/class/leds, die bei BLE-Verkehr blinkt; leer = keine")
    parser.add_argument("--ohne-kopplung", action="store_true",
                        help="ohne Kopplung und Verschlüsselung wie ältere Versionen (nur für Tests)")
    parser.add_argument("--verbose", action="store_true")
    ARGS = parser.parse_args()
    ARGS.device = ARGS.device or ["/dev/gmc800"]

    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    om = dbus.Interface(bus.get_object(BLUEZ, "/"), OM_IFACE)
    adapter = next((p for p, i in om.GetManagedObjects().items() if GATT_MGR in i), None)
    if adapter is None:
        sys.exit("Kein Bluetooth-Adapter mit GattManager1 gefunden")
    obj = bus.get_object(BLUEZ, adapter)
    props = dbus.Interface(obj, PROP_IFACE)
    props.Set(ADAPTER_IFACE, "Powered", dbus.Boolean(True))
    agent = None
    if ARGS.ohne_kopplung:
        log("Achtung: ohne Kopplung, Bluetooth unverschlüsselt (--ohne-kopplung)")
    else:
        # Koppelbar ohne Zeitgrenze: Ohne den Code vom Display kommt trotzdem niemand hinein.
        props.Set(ADAPTER_IFACE, "PairableTimeout", dbus.UInt32(0))
        props.Set(ADAPTER_IFACE, "Pairable", dbus.Boolean(True))
        agent = PairingAgent(bus, Display())
        mgr = dbus.Interface(bus.get_object(BLUEZ, "/org/bluez"), AGENT_MGR)
        mgr.RegisterAgent(agent.path, "DisplayOnly")
        mgr.RequestDefaultAgent(agent.path)
        log("Kopplung nur mit Code vom Display (Agent DisplayOnly, LE Secure Connections)")

    app = Application(bus)
    svc = Service(bus, app.path + "/service0", NUS_SVC)
    tx = TxChar(bus, svc.path + "/char0", svc)
    rx = RxChar(bus, svc.path + "/char1", svc, tx)
    tx.gmc = Gmc(ARGS.device, ARGS.baud, tx.send)
    led = Led(ARGS.led)
    rx.lock = tx.lock = lock = Lock(tx.gmc, led)
    tx.agent = agent
    claim = ClaimChar(bus, svc.path + "/char2", svc, lock)
    info = InfoChar(bus, svc.path + "/char3", svc)
    svc.chars = [tx, rx, claim, info]

    def device_changed(iface, changed, invalidated, path=None):
        if iface != DEV_IFACE:
            return
        if "Connected" in changed:
            log(f"{'Verbunden' if changed['Connected'] else 'Getrennt'}: {Lock.name(path)}")
            if not changed["Connected"]:
                lock.disconnected(path)
                if agent is not None:
                    agent.finished(path, "abgebrochen (getrennt)")
        # Nach dem Koppeln kann das Gerät unter seiner festen Adresse (anderer D-Bus-Pfad)
        # erscheinen; darum ohne Pfadvergleich.
        if (changed.get("Paired") or changed.get("Bonded")) and agent is not None:
            agent.finished(None, "erfolgreich")

    def device_removed(path, ifaces):
        if DEV_IFACE in ifaces:
            lock.disconnected(path)
            if agent is not None:
                agent.finished(path, "abgebrochen (Gerät entfernt)")

    bus.add_signal_receiver(device_changed, dbus_interface=PROP_IFACE, signal_name="PropertiesChanged",
                            bus_name=BLUEZ, path_keyword="path")
    bus.add_signal_receiver(device_removed, dbus_interface=OM_IFACE, signal_name="InterfacesRemoved", bus_name=BLUEZ)
    app.services = [svc]
    adv = Advertisement(bus)

    loop = GLib.MainLoop()

    def fail(what):
        return lambda e: (print(f"{what} fehlgeschlagen: {e}", file=sys.stderr), loop.quit())

    dbus.Interface(obj, GATT_MGR).RegisterApplication(
        app.path, {}, reply_handler=lambda: log(f"GATT-Dienst registriert, GMC-800 an {' / '.join(ARGS.device)}"),
        error_handler=fail("RegisterApplication"))
    dbus.Interface(obj, ADV_MGR).RegisterAdvertisement(
        adv.path, {}, reply_handler=lambda: log("Werbung aktiv (gmc800bridge, NUS)"),
        error_handler=fail("RegisterAdvertisement"))
    try:
        loop.run()
    finally:
        tx.gmc.close("beim Beenden geschlossen")
        led.give_back()
    sys.exit(1)


if __name__ == "__main__":
    main()
