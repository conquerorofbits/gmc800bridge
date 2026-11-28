# Gehäuse für die Pi-Brücke „gmc800bridge“

Parametrisches OpenSCAD-Modell ([`gehaeuse.scad`](gehaeuse.scad)) für Raspberry Pi Zero W,
LCD 16×2 (HD44780, parallel), drei Tasten, Abschaltknopf, WLAN-LED und je ein Poti für
Kontrast und Helligkeit. Außenmaß 124,8 × 72,8 × 45 mm.

Stand 9.11.2026: nur am Rechner konstruiert und gerendert, noch nicht gedruckt.
**Vor dem Druck nachmessen** (siehe unten), vor allem den LCD-Rahmen.

## Aufbau

- **Unterteil:** Pi auf vier Abstandshaltern (5 mm), Buchsen nach hinten: Micro-USB „GMC“
  (OTG zum GMC-800) und „5V“ (Strom). SD-Karte durch einen Schlitz in der rechten Wand.
  Lüftungsschlitze im Boden, vier Säulen für die Deckelschrauben.
- **Deckel:** Fenster für den LCD-Rahmen (bündig mit der Oberfläche), LCD an vier
  Abstandshaltern; links die Potis „Kontrast“ und „Licht“ und die WLAN-LED; unter dem
  Display die Tasten ▲ ▼ OK und der etwas versenkte „Aus“-Knopf (gegen versehentliches Drücken).
- **Tastenträger:** hält vier 6×6-Taster unter dem Deckel, die Beinchen gehen durch und
  werden unten verlötet. Die gedruckten **Tastenkappen** haben einen Flansch, damit sie nicht
  herausfallen.
- **Drehknopf** (optional) für 6-mm-Wellen mit D-Abflachung.

## Teile und Druck

| Datei | Anzahl | Hinweis |
|---|---|---|
| `stl/base.stl` | 1 | Boden aufs Bett, ohne Stützen |
| `stl/lid.stl` | 1 | Oberseite aufs Bett (liegt schon so), ohne Stützen |
| `stl/holder.stl` | 1 | |
| `stl/caps.stl` | 1 Satz (4) | Flansch unten |
| `stl/knob.stl` | 2 | nur wenn keine fertigen Knöpfe |

PLA oder PETG, 0,2 mm Schicht, 3 Wände. Die Beschriftung ist 0,5 mm vertieft.

STL neu erzeugen (nach Änderung von Maßen), alle Teile oder nur einzelne:

```bash
gehaeuse/export.sh
```

```bash
gehaeuse/export.sh lid caps
```

Parameter lassen sich auch ohne Ändern der Datei überschreiben:

```bash
OPENSCAD_ARGS='-D sw_h=4.3 -D lcd_frame_h=7.5' gehaeuse/export.sh
```

Das Skript sucht OpenSCAD im `PATH` und unter `/Applications/OpenSCAD.app`; sonst
`OPENSCAD=/pfad/zu/openscad` setzen.

## Kleinteile

- 4 × M3 × 10 Senkkopf, selbstschneidend (Deckel). Für Einschmelzmuttern `pillar_pil = 4.0`.
- 4 × M2,5 × 6 (Pi), 4 × M2,5 × 6 (LCD), 2 × M2,5 × 8 (Tastenträger), selbstschneidend in die
  Vorbohrungen (2,2 mm).
- 4 × Taster 6×6×5 mm (THT), 1 × LED 5 mm, 2 × Panel-Poti mit M7-Gewinde (z. B. WH148, 16 mm).

## Vorher nachmessen (Parameter oben in der Datei)

| Was | Parameter | Annahme |
|---|---|---|
| LCD-Rahmen Breite × Höhe | `lcd_frame` | 71,2 × 24,2 |
| Lage des Rahmens auf der Platine | `lcd_frame_off` | mittig |
| Höhe Rahmen über Platine | `lcd_frame_h` | 7,0 |
| Tasterhöhe inkl. Stößel | `sw_h` | 5,0 |
| Poti: Bohrung, Abstand Verdrehschutznase | `pot_hole`, `pot_tab` | 7,4 / 7,8 (0 = ohne) |
| Potiwelle | `knob_bore`, `knob_flat` | 6,1 / 4,6 (0 = Rändelwelle) |

Für Mini-Potis ohne Gewinde (z. B. RV09 aus dem ELEGOO-Kit) `pot_hole` auf den
Wellendurchmesser + 0,4 setzen, `pot_tab = 0`, und das Poti von innen festkleben.

Platz im Inneren: Zwischen LCD-Rückseite und Pi-Stiftleiste ist mit Dupont-Steckern auf
beiden Seiten Raum für ca. 11 mm Kabelbogen. Wer direkt lötet, kann `H` verkleinern
(LCD-Stecker reichen sonst bis ca. 3 mm über die Pi-Buchsen).

## Helligkeits-Poti verdrahten

Bisher hängt A (LCD-Pin 15) über 220 Ω an 5 V. Das Poti als veränderlichen Widerstand
**in Reihe** dazu schalten (Schleifer und ein Ende), den 220-Ω-Widerstand drin lassen, damit
die Hintergrund-LED bei Rechtsanschlag nicht ohne Vorwiderstand an 5 V liegt.
Ein 10-kΩ-Poti regelt dabei fast nur im ersten Zehntel des Drehwegs; 500 Ω bis 1 kΩ
lassen sich angenehmer einstellen. Das Kontrast-Poti bleibt wie bisher (Enden an 5 V/GND,
Schleifer an V0).

## Montage

1. Taster in den Träger stecken, Kabel an die Beinchen löten (Belegung siehe
   [`../WLAN/README.md`](../WLAN/README.md)), Kappen in den Deckel legen, Träger anschrauben.
2. LCD von innen mit dem Rahmen ins Fenster, mit vier M2,5-Schrauben befestigen.
3. Potis mit Mutter von außen, LED von innen einstecken (ggf. ein Tropfen Kleber).
4. Pi ins Unterteil schrauben (SD-Karte erst danach durch den Schlitz einstecken),
   verdrahten, Deckel aufsetzen und mit vier M3-Schrauben schließen.
