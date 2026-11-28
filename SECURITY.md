# Sicherheitslücken melden

gmc800bridge ist ein privates Bastelprojekt ohne Support und ohne Zusage zu Updates oder
Sicherheitskorrekturen (siehe [README](README.md) und [LICENSE](LICENSE)).

Hast du trotzdem eine Sicherheitslücke gefunden, melde sie bitte **nicht öffentlich** als Issue,
sondern über GitHub: Reiter **Security** → **Report a vulnerability** („Private vulnerability
reporting“). Ich sehe sie mir an, wenn ich dazu komme; eine Frist oder eine Korrektur kann ich
nicht zusagen.

Sicherheitsupdates für Raspberry Pi OS und seine Pakete (BlueZ, OpenSSL, stunnel, ser2net, Kernel …)
kommen von Raspberry Pi und Debian. Die Brücke schaltet dafür beim Einrichten automatische Updates
ein (`gmc800-updates`).
