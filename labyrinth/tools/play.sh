#!/bin/bash
# usage: play.sh <from-state|boot> <new-step-name> '<tcl actions>'
set -e
D="$(cd "$(dirname "$0")/.." && pwd)"; mkdir -p "$D/play"
export HOME=$TMPDIR SDL_VIDEODRIVER=offscreen
S=$TMPDIR/step_$2.tcl; sed -i "/^$2 /d" $D/play/text.log 2>/dev/null || true
{ echo "set ::step $2"; echo "set ::dir $D/play"; cat $D/tools/playlib.tcl; echo "$3"; echo finish; } > $S
if [ "$1" = boot ]; then
  timeout 300 openmsx -command "set mute on" -machine ${MACHINE:-Panasonic_FS-A1} -carta $D/out/Labyrinth_EN.rom -romtype Konami -script $S >/dev/null 2>&1 || true
else
  timeout 300 openmsx -command "set mute on" -savestate $TMPDIR/.openMSX/savestates/$1.oms -script $S >/dev/null 2>&1 || true
fi
ls $TMPDIR/.openMSX/savestates/$2.oms >/dev/null && grep "^$2 " $D/play/text.log | awk '$2=="cmd"{print "  > " $3 " " $4; next} $2=="pos"{print "  @ " $3,$4,$5,$6,$7; next}{print $3}' | uniq | while read a; do case "$a" in ">"*|"@"*) echo "$a"; continue;; esac; grep "^$a|" $D/translation_en.txt || echo "$a| <<MISSING>>"; done
