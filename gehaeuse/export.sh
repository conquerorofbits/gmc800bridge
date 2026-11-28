#!/bin/bash
# Exportiert die Gehäuseteile aus gehaeuse.scad als STL nach stl/.
#   ./export.sh              alle Teile
#   ./export.sh lid caps     nur diese Teile
# Weitere Parameter lassen sich per OPENSCAD_ARGS übergeben, z. B.:
#   OPENSCAD_ARGS='-D sw_h=4.3 -D lcd_frame_h=7.5' ./export.sh
set -euo pipefail

cd "$(dirname "$0")"

ALLE=(base lid holder caps knob)
TEILE=("${@:-${ALLE[@]}}")

# OpenSCAD suchen: Umgebungsvariable, PATH, macOS-App
OPENSCAD="${OPENSCAD:-}"
if [[ -z "$OPENSCAD" ]]; then
    if command -v openscad >/dev/null; then
        OPENSCAD=openscad
    elif [[ -x /Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD ]]; then
        OPENSCAD=/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD
    else
        echo "OpenSCAD nicht gefunden (OPENSCAD=/pfad/zu/openscad setzen)." >&2
        exit 1
    fi
fi

for t in "${TEILE[@]}"; do
    if [[ ! " ${ALLE[*]} " == *" $t "* ]]; then
        echo "Unbekanntes Teil „$t“ (möglich: ${ALLE[*]})." >&2
        exit 1
    fi
done

mkdir -p stl
fehler=0
for t in "${TEILE[@]}"; do
    printf '%-7s … ' "$t"
    # shellcheck disable=SC2086
    if log=$("$OPENSCAD" -o "stl/$t.stl" -D "part=\"$t\"" ${OPENSCAD_ARGS:-} gehaeuse.scad 2>&1); then
        if grep -q "WARNING" <<<"$log"; then
            echo "fertig, mit Warnungen:"
            grep "WARNING" <<<"$log" | sed 's/^/    /'
        else
            echo "fertig ($(du -h "stl/$t.stl" | cut -f1 | tr -d ' '))"
        fi
    else
        echo "Fehler:"
        sed 's/^/    /' <<<"$log"
        fehler=1
    fi
done
exit $fehler
