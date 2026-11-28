// Gehäuse für die Pi-Brücke „gmc800bridge“
// Raspberry Pi Zero W, LCD 16×2 (HD44780, parallel, 80×36 mm), 3 Tasten (auf/ab/Eingabe),
// Abschaltknopf (GPIO3), WLAN-LED (GPIO17), je ein Poti für Kontrast und Helligkeit.
//
// Aufbau: Unterteil (Pi auf Abstandshaltern, Buchsen hinten) + Deckel (LCD, Tasten, LED, Potis).
// Alle Maße in mm, Koordinaten „innen“: Ursprung = innere Ecke vorne links auf dem Boden,
// x nach rechts, y nach hinten.
//
// Ausgabe einzelner Teile:
//   openscad -D 'part="base"' -o unterteil.stl gehaeuse.scad
// part: "assembly" (Ansicht), "base", "lid", "holder", "caps", "knob"
// Teile, die gedruckt werden, liegen bereits in Druckrichtung.

part = "assembly";

/* ---------- Gehäuse ---------- */
W       = 120;   // Innenbreite
D       = 68;    // Innentiefe
H       = 45;    // Außenhöhe gesamt (Unterteil + Deckel)
wall    = 2.4;   // Wandstärke
floor_t = 2.0;   // Bodenstärke
lid_t   = 2.4;   // Deckelstärke
r_out   = 3;     // Eckenradius außen
fit     = 0.3;   // Spiel Deckelrand ↔ Wand
lip_h   = 3;     // Höhe des Zentrierrands am Deckel
lip_t   = 1.2;

OW = W + 2*wall;
OD = D + 2*wall;
Hb = H - lid_t;  // Höhe Unterteil

labels    = true;   // Beschriftung im Deckel und an der Rückwand
label_dep = 0.5;
font      = "Liberation Sans:style=Bold";

/* ---------- Deckelschrauben (M3 selbstschneidend, Senkkopf) ---------- */
pillar_d   = 7;
pillar_pil = 2.6;   // Vorbohrung M3 (für Einschmelzmutter M3: ~4.0)
lid_screw  = 3.4;
lid_csk    = 6.4;
pillars = [[4, 4], [W-4, 4], [4, D-4], [30, D-4]];

/* ---------- LCD 1602 ---------- */
lcd_pcb   = [80, 36, 1.6];
lcd_pos   = [W - 4 - 80, D - 4 - 36];   // linke vordere Ecke der Platine
lcd_holes = [[2.5, 2.5], [77.5, 2.5], [2.5, 33.5], [77.5, 33.5]];
lcd_hole_pil = 2.2;   // M2.5 selbstschneidend (Löcher im LCD: Ø3)
lcd_frame = [71.2, 24.2];          // schwarzer Metallrahmen – nachmessen!
lcd_frame_off = [(80 - 71.2)/2, (36 - 24.2)/2];  // Lage des Rahmens auf der Platine
lcd_frame_h = 7.0;    // Höhe Rahmen über Platine – nachmessen!
lcd_win_clr = 0.4;    // Spiel rund um den Rahmen
// Rahmen schließt bündig mit der Deckeloberfläche ab → Abstandshalter:
lcd_standoff = lcd_frame_h - lid_t;

/* ---------- Raspberry Pi Zero W ---------- */
pi_size  = [65, 30, 1.4];
pi_holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 26.5], [61.5, 26.5]];
pi_standoff = 5;
pi_pil   = 2.2;      // M2.5 selbstschneidend
// Pi um 180° gedreht: Buchsenkante hinten, SD-Karte rechts.
pi_right = W - 0.5;  // rechte Platinenkante (Seite mit SD-Karte)
pi_back  = D - 1.5;  // Buchsenkante (Stecker stehen ~1 mm über)
function pi_xy(l) = [pi_right - l[0], pi_back - l[1]];   // Pi-Koordinaten → innen
pi_top_z = floor_t + pi_standoff + pi_size[2];
usb_ports = [[41.4, "GMC"], [54.0, "5V"]];   // x-Lage auf dem Pi: USB (OTG), PWR
usb_cut   = [11, 7.5];  // Ausschnitt für Micro-USB-Stecker mit Umspritzung
hdmi_cut  = false;      // Mini-HDMI (x = 12.4) mit ausschneiden
sd_y      = 16.5;       // Mitte SD-Karte auf dem Pi
sd_cut    = [14, 4];

/* ---------- Tasten (6×6-Taster in gedrucktem Träger) ---------- */
sw_size   = 6.2;   // Tasterkörper + Spiel
sw_h      = 5.0;   // Höhe Taster inkl. Stößel (6×6×5) – bei 6×6×4.3 ändern
sw_pins   = [6.5, 4.5];  // Rastermaß der Beinchen
preload   = 0.2;
cap_hole  = 7.0;
cap_d     = 6.4;
cap_fl_d  = 10;
cap_fl_t  = 1.2;
row_y     = 13;
// [x, Überstand über Deckel, Beschriftung]
buttons = [[52, 1.5, "up"], [68, 1.5, "down"], [84, 1.5, "OK"], [106, -0.6, "Aus"]];
hold_x  = [39, 114];      // Länge des Trägers
hold_w  = 11;
hold_t  = 3;
hold_pocket = 1.5;
hold_posts  = [42, 111];
hold_screw  = 2.8;
sw_base_z = -cap_fl_t - sw_h + preload;         // Unterkante Taster (Deckelunterseite = 0)
hold_top  = sw_base_z + hold_pocket;            // Oberkante Träger

/* ---------- LED ---------- */
led_pos = [15, 7];
led_d   = 5.2;   // 5-mm-LED; für 3 mm: 3.1

/* ---------- Potis (Panel, z. B. WH148 16 mm, Gewinde M7) ---------- */
pot_hole  = 7.4;
pot_tab   = 7.8;   // Abstand Verdrehschutz-Nase; 0 = ohne
pot_body  = 17;
// [x, y, Beschriftung]
pots = [[15, 47, "Kontrast"], [15, 22, "Licht"]];

/* ---------- Drehknopf (optional) ---------- */
knob_d    = 16;
knob_h    = 13;
knob_bore = 6.1;
knob_flat = 4.6;   // D-Welle: Maß über Abflachung; 0 = rund (Rändelwelle)

$fn = 48;

/* ================= Hilfen ================= */
module rrect(s, r) { offset(r) offset(-r) square(s); }
module at_inner() { translate([wall, wall, 0]) children(); }

module pillar_2d(p, r) {
    hull() {
        translate(p) circle(d = r);
        if (p[0] < r + 2)       translate([-0.5, p[1] - r/2]) square([0.5, r]);
        if (p[0] > W - r - 2)   translate([W, p[1] - r/2]) square([0.5, r]);
        if (p[1] < r + 2)       translate([p[0] - r/2, -0.5]) square([r, 0.5]);
        if (p[1] > D - r - 2)   translate([p[0] - r/2, D]) square([r, 0.5]);
    }
}

module arrow(up = true) {
    rotate(up ? 0 : 180) polygon([[-2.2, -1.6], [2.2, -1.6], [0, 2.0]]);
}

module label_2d(s, size = 3.2) {
    if (s == "up") arrow(true);
    else if (s == "down") arrow(false);
    else text(s, size = size, font = font, halign = "center", valign = "center");
}

/* ================= Unterteil ================= */
module base() {
    difference() {
        union() {
            difference() {
                linear_extrude(Hb) rrect([OW, OD], r_out);
                at_inner() translate([0, 0, floor_t]) linear_extrude(Hb) rrect([W, D], 0.8);
            }
            // Säulen für die Deckelschrauben
            at_inner() linear_extrude(Hb) for (p = pillars) pillar_2d(p, pillar_d);
            // Abstandshalter Pi
            at_inner() for (h = pi_holes) translate(pi_xy(h))
                cylinder(d = 5.5, h = floor_t + pi_standoff);
        }
        // Vorbohrungen
        at_inner() for (p = pillars) translate([p[0], p[1], Hb - 12]) cylinder(d = pillar_pil, h = 13);
        at_inner() for (h = pi_holes) translate([pi_xy(h)[0], pi_xy(h)[1], 0.8]) cylinder(d = pi_pil, h = 20);
        // Micro-USB (GMC-800 per OTG, Strom) in der Rückwand
        at_inner() for (u = usb_ports) {
            x = pi_xy([u[0], 0])[0];
            translate([x, D - 1, pi_top_z + 1.4]) rotate([-90, 0, 0])
                linear_extrude(wall + 2) offset(1) square(usb_cut - [2, 2], center = true);
        }
        if (hdmi_cut) at_inner() translate([pi_xy([12.4, 0])[0], D - 1, pi_top_z + 1.6])
            rotate([-90, 0, 0]) linear_extrude(wall + 2) offset(1) square([14, 7.5], center = true);
        // SD-Karte in der rechten Wand, mit Griffmulde
        at_inner() translate([W - 1, pi_xy([0, sd_y])[1] - sd_cut[0]/2, pi_top_z - 1.5])
            cube([wall + 2, sd_cut[0], sd_cut[1]]);
        at_inner() translate([W + wall + 4.2, pi_xy([0, sd_y])[1], pi_top_z + 0.5])
            rotate([90, 0, 0]) cylinder(r = 5, h = sd_cut[0] + 6, center = true);
        // Lüftungsschlitze unter dem Pi
        at_inner() for (x = [pi_right - 55 : 6 : pi_right - 10])
            translate([x, pi_back - 21, -1]) linear_extrude(floor_t + 2)
                hull() { circle(d = 2.4); translate([0, 12]) circle(d = 2.4); }
        // Beschriftung Rückwand
        if (labels) at_inner() for (u = usb_ports)
            translate([pi_xy([u[0], 0])[0], D + wall - label_dep, pi_top_z + 1.4 + usb_cut[1]/2 + 4.5])
                rotate([90, 0, 180]) linear_extrude(label_dep + 0.1)
                    text(u[1], size = 4, font = font, halign = "center", valign = "center");
    }
}

/* ================= Deckel (Unterseite = z 0, Oberseite = lid_t) ================= */
module lid() {
    difference() {
        union() {
            linear_extrude(lid_t) rrect([OW, OD], r_out);
            // Zentrierrand
            at_inner() translate([0, 0, -lip_h]) linear_extrude(lip_h + 0.01) difference() {
                offset(-fit) square([W, D]);
                offset(-fit - lip_t) square([W, D]);
                for (p = pillars) offset(0.6) pillar_2d(p, pillar_d);
            }
            // LCD-Abstandshalter
            at_inner() for (h = lcd_holes) translate([lcd_pos[0] + h[0], lcd_pos[1] + h[1], -lcd_standoff])
                cylinder(d = 5, h = lcd_standoff + 0.01);
            // Pfosten für den Tastenträger
            at_inner() for (x = hold_posts) translate([x, row_y, hold_top])
                cylinder(d = 6, h = -hold_top + 0.01);
        }
        // LCD-Fenster für den Rahmen
        at_inner() translate([lcd_pos[0] + lcd_frame_off[0] - lcd_win_clr,
                              lcd_pos[1] + lcd_frame_off[1] - lcd_win_clr, -1])
            linear_extrude(lid_t + 2) offset(0.5) offset(-0.5)
                square(lcd_frame + 2*[lcd_win_clr, lcd_win_clr]);
        at_inner() for (h = lcd_holes)
            translate([lcd_pos[0] + h[0], lcd_pos[1] + h[1], -lcd_standoff - 1])
                cylinder(d = lcd_hole_pil, h = lcd_standoff + 1 + lid_t - 0.8);
        // Tastenlöcher
        at_inner() for (b = buttons) translate([b[0], row_y, -1]) cylinder(d = cap_hole, h = lid_t + 2);
        at_inner() for (x = hold_posts) translate([x, row_y, hold_top - 1]) cylinder(d = 2.2, h = -hold_top + 1 + lid_t - 0.8);
        // LED
        at_inner() translate([led_pos[0], led_pos[1], -1]) cylinder(d = led_d, h = lid_t + 2);
        // Potis mit Verdrehschutz (Tasche von unten)
        at_inner() for (p = pots) {
            translate([p[0], p[1], -1]) cylinder(d = pot_hole, h = lid_t + 2);
            if (pot_tab > 0) translate([p[0], p[1] + pot_tab, -1])
                linear_extrude(1 + 1.4) square([1.8, 3.0], center = true);
        }
        // Senkkopfschrauben
        at_inner() for (p = pillars) translate([p[0], p[1], 0]) {
            translate([0, 0, -lip_h - 1]) cylinder(d = lid_screw, h = lid_t + lip_h + 2);
            translate([0, 0, lid_t - (lid_csk - lid_screw)/2]) cylinder(d1 = lid_screw, d2 = lid_csk, h = (lid_csk - lid_screw)/2 + 0.01);
        }
        // Beschriftung
        if (labels) at_inner() translate([0, 0, lid_t - label_dep]) linear_extrude(label_dep + 0.1) {
            for (b = buttons) translate([b[0], row_y + 9]) label_2d(b[2]);
            for (p = pots) translate([p[0], p[1] + 11.5]) label_2d(p[2], 3);
            translate([led_pos[0] + 5, led_pos[1]]) text("WLAN", size = 2.8, font = font, valign = "center");
        }
    }
}

/* ================= Tastenträger (unter den Deckel geschraubt) ================= */
module holder() {
    difference() {
        translate([hold_x[0], row_y - hold_w/2, 0]) linear_extrude(hold_t) rrect([hold_x[1] - hold_x[0], hold_w], 1.5);
        for (b = buttons) translate([b[0], row_y, 0]) {
            translate([-sw_size/2, -sw_size/2, hold_t - hold_pocket]) cube([sw_size, sw_size, hold_pocket + 1]);
            for (sx = [-1, 1], sy = [-1, 1]) translate([sx*sw_pins[0]/2, sy*sw_pins[1]/2, -1]) cylinder(d = 1.4, h = hold_t + 2, $fn = 12);
        }
        for (x = hold_posts) translate([x, row_y, -1]) cylinder(d = hold_screw, h = hold_t + 2);
    }
}

/* ================= Tastenkappe (Flansch unten) ================= */
module cap(protrude) {
    cylinder(d = cap_fl_d, h = cap_fl_t);
    translate([0, 0, cap_fl_t - 0.01]) cylinder(d = cap_d, h = lid_t + protrude + 0.01);
}

/* ================= Drehknopf ================= */
module knob() {
    difference() {
        union() {
            cylinder(d = knob_d, h = knob_h - 1, $fn = 72);
            translate([0, 0, knob_h - 1]) cylinder(d1 = knob_d, d2 = knob_d - 2, h = 1, $fn = 72);
        }
        for (a = [0 : 15 : 359]) rotate(a) translate([knob_d/2 + 0.3, 0, 1.5]) cylinder(d = 1.6, h = knob_h, $fn = 12);
        translate([0, 0, -0.01]) linear_extrude(knob_h - 2) intersection() {
            circle(d = knob_bore);
            if (knob_flat > 0) translate([-knob_bore/2, -knob_bore/2]) square([knob_bore, knob_flat]);
        }
        // Markierung
        translate([0, knob_d/2 - 2.5, knob_h - 0.6]) cylinder(d = 1.6, h = 1);
    }
}

/* ================= Attrappen für die Ansicht ================= */
module ghosts() {
    lid_z = Hb;
    // LCD
    color("green") at_inner() translate([lcd_pos[0], lcd_pos[1], lid_z - lcd_standoff - lcd_pcb[2]])
        difference() { cube(lcd_pcb); for (h = lcd_holes) translate([h[0], h[1], -1]) cylinder(d = 3, h = 4); }
    color([0.15, 0.15, 0.15]) at_inner() translate([lcd_pos[0] + lcd_frame_off[0], lcd_pos[1] + lcd_frame_off[1], lid_z - lcd_standoff])
        cube([lcd_frame[0], lcd_frame[1], lcd_frame_h]);
    color("gold") at_inner() for (i = [0:15]) translate([lcd_pos[0] + 8 + i*2.54, lcd_pos[1] + 33.5, lid_z - lcd_standoff - lcd_pcb[2] - 16])
        cube([2.5, 2.5, 16], center = false);
    // Pi
    color("darkgreen") at_inner() translate([pi_right - pi_size[0], pi_back - pi_size[1], floor_t + pi_standoff]) cube(pi_size);
    color("silver") at_inner() for (u = usb_ports) translate([pi_xy([u[0], 0])[0] - 4, pi_back - 5, pi_top_z]) cube([8, 6, 3]);
    color("black") at_inner() translate([pi_xy([7.1 + 50.8, 0])[0], pi_xy([0, 27.8])[1], pi_top_z]) cube([50.8, 5.1, 2.5 + 14]);
    // Potis
    color("gray") at_inner() for (p = pots) translate([p[0], p[1], lid_z - 9]) cylinder(d = pot_body, h = 9);
    color("gray") at_inner() for (p = pots) translate([p[0], p[1], lid_z]) cylinder(d = 6, h = lid_t + 10);
    // Taster
    color("dimgray") at_inner() for (b = buttons) translate([b[0] - 3, row_y - 3, lid_z + sw_base_z]) cube([6, 6, 3.5]);
    color("red") at_inner() translate([led_pos[0], led_pos[1], lid_z - 6]) cylinder(d = 5, h = 6 + lid_t);
}

module assembly() {
    color("lightsteelblue") base();
    color("whitesmoke") translate([0, 0, Hb]) lid();
    color("orange") translate([wall, wall, Hb + hold_top - hold_t]) holder();
    color("orange") for (b = buttons) translate([wall + b[0], wall + row_y, Hb - cap_fl_t]) cap(b[1]);
    ghosts();
}

/* ================= Auswahl ================= */
if (part == "assembly") assembly();
else if (part == "base") base();
else if (part == "lid") translate([0, OD, lid_t]) rotate([180, 0, 0]) lid();   // Oberseite aufs Bett
else if (part == "holder") translate([-hold_x[0], -row_y + hold_w/2, 0]) holder();
else if (part == "caps") for (i = [0 : len(buttons) - 1]) translate([i * (cap_fl_d + 4), 0, 0]) cap(buttons[i][1]);
else if (part == "knob") for (i = [0 : 1]) translate([i * (knob_d + 4), 0, 0]) knob();
