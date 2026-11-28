/*
 * lcd-text: schreibt zwei Zeilen aufs LCD (HD44780, parallel im 4-Bit-Modus). Für die Meldungen,
 * wenn wlan-menu nicht läuft: beim Start (lcd-text.service, lange bevor wlan-menu nach ~1 min
 * auf NetworkManager wartend startet) und beim Herunterfahren (lcd-poweroff.service,
 * lcd-reboot.service, nachdem wlan-menu beendet ist).
 *
 * Bewusst in C und ohne libgpiod: nur die GPIO-Schnittstelle des Kernels (linux/gpio.h,
 * uAPI v2). Python bräuchte auf dem Zero W allein für „import gpiod“ ~1 s CPU und bremste
 * den Start. Das Programm schreibt die beiden Zeilen, gibt die Leitungen frei und endet; die
 * Anzeige bleibt stehen, bis wlan-menu das LCD neu initialisiert.
 *
 * Aufruf: lcd-text [-p RS,E,D4,D5,D6,D7] [-c Spalten] [-d /dev/gpiochipN] "Zeile 1" ["Zeile 2"]
 * Übersetzen: gcc -O2 -Wall -o lcd-text lcd-text.c   (macht setup.sh)
 */
#include <errno.h>
#include <fcntl.h>
#include <linux/gpio.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

enum { RS, E, D4 };          /* Bitnummern der Leitungen in der Anforderung; D4..D7 = 2..5 */
#define NLINES 6

static int fd = -1;
static int cols = 16;

static void pause_us(long us)
{
    struct timespec t = { us / 1000000, (us % 1000000) * 1000 };
    while (nanosleep(&t, &t) < 0 && errno == EINTR)
        ;
}

static void set(unsigned bits, unsigned mask)
{
    struct gpio_v2_line_values v = { .bits = bits, .mask = mask };
    if (ioctl(fd, GPIO_V2_LINE_SET_VALUES_IOCTL, &v) < 0) {
        perror("lcd-text: GPIO setzen");
        exit(1);
    }
}

static void nibble(unsigned n, int rs)
{
    unsigned bits = (rs ? 1u << RS : 0) | ((n & 0xF) << D4);
    set(bits, (1u << RS) | (0xFu << D4) | (1u << E));   /* RS und Daten bei E = 0 anlegen */
    set(1u << E, 1u << E);
    pause_us(1);                                        /* Freigabeimpuls ≥ 450 ns */
    set(0, 1u << E);                                    /* übernimmt bei fallender Flanke */
}

static void wr(unsigned v, int rs)
{
    nibble(v >> 4, rs);
    nibble(v, rs);
    pause_us(50);                                       /* Befehlsdauer 37 µs */
}

static void cmd(unsigned c)
{
    wr(c, 0);
    if (c <= 0x02)
        pause_us(2000);                                 /* Löschen/Home 1,52 ms */
}

/* Umlaute, ß und ° als eigene Zeichen im CGRAM (Codes 0–7), weil die Zeichensatz-ROMs der
 * Displays verschieden sind; gleiche Muster und Reihenfolge wie LCD_GLYPHS in wlan-menu. */
static const unsigned char glyphs[8][8] = {
    { 0x0A, 0x00, 0x0E, 0x01, 0x0F, 0x11, 0x0F, 0x00 },  /* 0 ä */
    { 0x0A, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E, 0x00 },  /* 1 ö */
    { 0x0A, 0x00, 0x11, 0x11, 0x11, 0x13, 0x0D, 0x00 },  /* 2 ü */
    { 0x0A, 0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x00 },  /* 3 Ä */
    { 0x0A, 0x0E, 0x11, 0x11, 0x11, 0x11, 0x0E, 0x00 },  /* 4 Ö */
    { 0x0A, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E, 0x00 },  /* 5 Ü */
    { 0x0C, 0x12, 0x12, 0x14, 0x12, 0x11, 0x16, 0x00 },  /* 6 ß */
    { 0x0C, 0x12, 0x12, 0x0C, 0x00, 0x00, 0x00, 0x00 },  /* 7 ° */
};

static void load_glyphs(void)
{
    cmd(0x40);                                          /* CGRAM ab Adresse 0 */
    for (int i = 0; i < 8; i++)
        for (int r = 0; r < 8; r++)
            wr(glyphs[i][r], 1);
}

/* Eine Zeile schreiben, auf `cols` mit Leerzeichen aufgefüllt. UTF-8-Umlaute, ß und ° wie in
 * wlan-menu (eigene Zeichen); andere Nicht-ASCII-Zeichen werden zu „?“. */
static void line(int row, const char *s)
{
    int n = 0;
    cmd(0x80 | (row ? 0x40 : 0x00));
    for (const unsigned char *p = (const unsigned char *)s; *p && n < cols; p++) {
        unsigned c = *p;
        if (c >= 0x80) {
            if (c == 0xC3 && p[1]) {
                switch (*++p) {
                case 0xA4: c = 0; break;                /* ä */
                case 0xB6: c = 1; break;                /* ö */
                case 0xBC: c = 2; break;                /* ü */
                case 0x84: c = 3; break;                /* Ä */
                case 0x96: c = 4; break;                /* Ö */
                case 0x9C: c = 5; break;                /* Ü */
                case 0x9F: c = 6; break;                /* ß */
                default: c = '?';
                }
            } else if (c == 0xC2 && p[1] == 0xB0) {
                p++;
                c = 7;                                  /* ° */
            } else {
                c = '?';
                while ((p[1] & 0xC0) == 0x80)
                    p++;
            }
        }
        wr(c, 1);
        n++;
    }
    for (; n < cols; n++)
        wr(' ', 1);
}

static void usage(void)
{
    fprintf(stderr, "Aufruf: lcd-text [-p RS,E,D4,D5,D6,D7] [-c Spalten] [-d Gerät] "
                    "\"Zeile 1\" [\"Zeile 2\"]\n");
    exit(2);
}

int main(int argc, char **argv)
{
    const char *chip = "/dev/gpiochip0";
    const char *pins = "25,24,23,22,27,18";
    int opt;
    while ((opt = getopt(argc, argv, "p:c:d:")) != -1) {
        switch (opt) {
        case 'p': pins = optarg; break;
        case 'c': cols = atoi(optarg); break;
        case 'd': chip = optarg; break;
        default: usage();
        }
    }
    if (cols < 1 || cols > 40 || optind >= argc)
        usage();
    const char *l1 = argv[optind];
    const char *l2 = optind + 1 < argc ? argv[optind + 1] : "";

    struct gpio_v2_line_request req;
    memset(&req, 0, sizeof req);
    char *list = strdup(pins), *save = NULL;
    for (char *tok = strtok_r(list, ",", &save); tok; tok = strtok_r(NULL, ",", &save)) {
        if (req.num_lines == NLINES)
            usage();
        req.offsets[req.num_lines++] = (unsigned)atoi(tok);
    }
    free(list);
    if (req.num_lines != NLINES) {
        fprintf(stderr, "lcd-text: -p braucht sechs GPIO-Nummern (RS,E,D4,D5,D6,D7)\n");
        return 2;
    }
    req.config.flags = GPIO_V2_LINE_FLAG_OUTPUT;
    req.config.num_attrs = 1;
    req.config.attrs[0].attr.id = GPIO_V2_LINE_ATTR_ID_OUTPUT_VALUES;
    req.config.attrs[0].attr.values = 0;                /* alle Leitungen low */
    req.config.attrs[0].mask = (1u << NLINES) - 1;
    strncpy(req.consumer, "lcd-text", sizeof req.consumer - 1);

    /* So früh im Start fehlt das Gerät eventuell noch: bis zu 5 s nachsehen. */
    int chipfd = -1;
    for (int i = 0; i < 50 && (chipfd = open(chip, O_RDONLY | O_CLOEXEC)) < 0 && errno == ENOENT; i++)
        pause_us(100000);
    if (chipfd < 0) {
        fprintf(stderr, "lcd-text: %s: %s\n", chip, strerror(errno));
        return 1;
    }
    if (ioctl(chipfd, GPIO_V2_GET_LINE_IOCTL, &req) < 0) {
        fprintf(stderr, "lcd-text: GPIO anfordern: %s\n", strerror(errno));
        return 1;
    }
    close(chipfd);
    fd = req.fd;

    pause_us(50000);                                    /* > 40 ms nach dem Einschalten */
    nibble(0x03, 0); pause_us(4500);                    /* Rücksetzfolge laut Datenblatt, */
    nibble(0x03, 0); pause_us(200);                     /* dann 4 Bit */
    nibble(0x03, 0); pause_us(200);
    nibble(0x02, 0); pause_us(200);
    cmd(0x28);                                          /* 4 Bit, 2 Zeilen */
    cmd(0x08);                                          /* Anzeige aus */
    cmd(0x01);                                          /* löschen */
    cmd(0x06);                                          /* Eintragsmodus */
    cmd(0x0C);                                          /* Anzeige an, ohne Marke */
    load_glyphs();
    line(0, l1);
    line(1, l2);
    close(fd);
    return 0;
}
