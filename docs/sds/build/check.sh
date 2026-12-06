#!/bin/sh
# usage: sh check.sh <filter>   (run from docs/sds/build)
S=~/.claude/skills/diagram-design/scripts
PV=/c/Users/LAPTER.PK/AppData/Local/Temp/claude/s/033704012555/scratchpad
for f in $(find ../diagrams -name "*$1*.html" | sort); do
  py -3.12 $S/self_check.py "$f" | grep -v "^OK"
  py -3.12 $S/verify_geometry.py "$f" | grep -v "0 finding"
  n=$(basename "$f" .html)
  $PV/pwvenv/Scripts/python.exe $S/export_png.py "$f" "$PV/preview/$n.png" 1 >/dev/null 2>"$PV/preview/$n.err" || cat "$PV/preview/$n.err"
done
