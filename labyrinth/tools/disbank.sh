#!/bin/bash
# usage: disbank.sh <state> <bank> <outfile>  - disassemble an area bank mapped at 0x6000
D="$(cd "$(dirname "$0")/.." && pwd)"
cat > $TMPDIR/db.tcl <<EOT
set mute on
poke 0x6000 $2
source $D/tools/dis.tcl
dis 0x6000 0x8000 $3
exit
EOT
HOME=$TMPDIR SDL_VIDEODRIVER=offscreen timeout 100 openmsx -command "set mute on" -savestate $TMPDIR/.openMSX/savestates/$1.oms -script $TMPDIR/db.tcl >/dev/null 2>&1
