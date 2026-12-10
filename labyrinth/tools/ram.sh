#!/bin/bash
# usage: ram.sh <state> <outfile> - dump 64K CPU-visible memory from a savestate
cat > $TMPDIR/r.tcl <<EOT
set mute on
set f [open $2 w]; fconfigure \$f -translation binary
puts -nonewline \$f [debug read_block memory 0 65536]; close \$f; exit
EOT
HOME=$TMPDIR SDL_VIDEODRIVER=offscreen timeout 60 openmsx -command "set mute on" -savestate $TMPDIR/.openMSX/savestates/$1.oms -script $TMPDIR/r.tcl >/dev/null 2>&1
