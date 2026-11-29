#!/bin/bash
# Rebuild, DRC and export every board variant: ./export.sh   (or ./export.sh jst tht for one)
set -euo pipefail
cd "$(dirname "$0")"
PY=${KICAD_PY:-/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3}
variants=("$*")
[ $# -eq 0 ] && variants=("" "tht" "jst" "jst tht")
for v in "${variants[@]}"; do
  s=""; for w in $v; do s="$s-$w"; done
  n=power-monitor$s
  "$PY" build.py $v 2>&1 | grep -v stdpbase
  kicad-cli pcb drc --severity-error --exit-code-violations -o "$n-drc.rpt" "$n.kicad_pcb" >/dev/null || { echo "DRC failed: $n-drc.rpt"; exit 1; }
  rm -f "$n-drc.rpt"
  mkdir -p "gerbers$s"
  kicad-cli pcb export gerbers -o "gerbers$s/" "$n.kicad_pcb" >/dev/null
  kicad-cli pcb export drill -o "gerbers$s/" "$n.kicad_pcb" >/dev/null
  kicad-cli pcb export pos --format csv --units mm -o "$n-pos.csv" "$n.kicad_pcb" >/dev/null
  rm -f "$n-gerbers.zip"; (cd "gerbers$s" && zip -q "../$n-gerbers.zip" ./*)
  kicad-cli pcb render --side top --width 1600 --height 1600 --quality high -o "render-top$s.png" "$n.kicad_pcb" >/dev/null 2>&1
  echo "ok $n"
done
