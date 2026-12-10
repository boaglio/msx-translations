set mute on
set throttle off
set save_settings_on_exit false
array set ::km {
  space {8 1} left {8 16} up {8 32} down {8 64} right {8 128}
  ret {7 128} esc {7 4} f1 {6 32} f2 {6 64} f3 {6 128} f4 {7 1} f5 {7 2}
  shift {6 1} ctrl {6 2} graph {6 4} tab {7 8} bs {7 32} sel {7 64}
}
set ::t 0.0
proc w {s} { set ::t [expr {$::t+$s}] }
proc k {key {d 0.15} {gap 0.25}} {
  lassign $::km($key) r b
  after time $::t "keymatrixdown $r $b"
  set ::t [expr {$::t+$d}]
  after time $::t "keymatrixup $r $b"
  set ::t [expr {$::t+$gap}]
}
proc kn {key n} { for {set i 0} {$i<$n} {incr i} { k $key } }
# throttle must be on for a moment before a screenshot, or frames loaded from a savestate come out black
proc shot {n} { after time $::t "set throttle on"; set ::t [expr {$::t+0.3}]; after time $::t "screenshot -raw $::dir/$n.png; set throttle off" }
set ::log [open $::dir/text.log a]
debug set_bp 0x5A06 {1} {
  puts $::log "$::step [format %.2f [machine_info time]] [format %04x [reg hl]] [format %02x [peek 0xd8d0]]"; flush $::log
}
proc finish {} {
  after time $::t { set throttle on }
  set ::t [expr {$::t+0.3}]
  after time $::t {
    screenshot -raw $::dir/s$::step.png
    savestate $::step
    close $::log
    exit
  }
}
array set ::V {OPEN 1 ASK 2 HIT 3 CLOSE 4 INSULT 5 PRAISE 6 CALL 7 GIVE 8 PUTIN 9 DROP 10 EAT 11 THROW 12 USE 13 ITEMS 14 TAKE 15 TIME 16 SAVE 17 LOAD 18
 ALPH 20 ROCK 21 WALL 22 GOBLIN 23 DIDYMUS 24 DOOR 25 KNOCKER 26 JARETH 27 FIREY 28 HOGGLE 29 RALPH 30 LUDO 31 WISEMAN 32
 LEG 34 HEAD 35 STONE 36 BOARD 37 KEY 38 BALL 39 COLOGNE 40 CENT1 41 CENT25 42 DOLLAR 43 TICKET 44 HAND 45 SCISSORS 46 VIDEO 47 BRACELET 48 HELMET 49 POPCORN 50 LOG 51 PEACH 52 RING 53 RULEBOOK 54}
proc do {v o} {
  after time $::t "poke 0xd252 $::V($v); if {$::V($o) >= 34} { poke 0xd254 $::V($o) } else { poke 0xd253 $::V($o) }; puts \$::log \"\$::step cmd $v $o\""
  set ::t [expr {$::t+0.3}]
  k space; w 3
}
proc pos {} { after time $::t { puts $::log "$::step pos seg=[peek 0xd004] x=[format %02x [peek 0xd405]] y=[format %02x [peek 0xd406]] area=[peek 0xd000] bank6=[format %02x [peek 0xd8ce]]" } }
proc ent {} { after time $::t { puts $::log "$::step pos ent seg=[peek 0xe021] x=[format %02x [peek 0xe01e]] y=[format %02x [peek 0xe01f]] trap=[peek 0xd40d]" } }
# goto: move along one axis until reaching target (feedback loop). axis x|y, target value
proc go {axis target {n 200}} {
  set ::t [expr {$::t+0.05}]
  after time $::t [list goStep $axis $target $n]
  set ::t [expr {$::t+4}]
}
proc goStep {axis target n {prev -1}} {
  keymatrixup 8 0xf0
  set v [peek [expr {$axis eq "x" ? 0xd405 : 0xd406}]]
  if {$v == $target || $n <= 0 || ($prev >= 0 && abs($v-$prev) > 0x40)} { puts $::log "$::step pos GO $axis=[format %02x $v] (want [format %02x $target])"; return }
  if {$axis eq "x"} { keymatrixdown 8 [expr {$v < $target ? 128 : 16}] } else { keymatrixdown 8 [expr {$v < $target ? 64 : 32}] }
  after time 0.02 [list goStep $axis $target [expr {$n-1}] $v]
}
# mem LABEL ADDR LEN : log a hex dump of LEN bytes at ADDR plus player position
proc memlog {lbl a n} { puts $::log "$::step pos $lbl=[binary encode hex [debug read_block memory $a $n]] me=[format %02x [peek 0xd405]],[format %02x [peek 0xd406]]"; flush $::log }
proc mem {lbl a n} { after time $::t [list memlog $lbl $a $n] }
# path {x 0xa0 y 0x68 w 0.5 m label ...}: hold direction keys continuously through waypoints.
# Stops on reach, on stall (no movement 0.4s) or when area changes. Logs each leg. Runs async; then evals $::ondone.
proc path {wps} { set ::t [expr {$::t+0.05}]; after time $::t [list pathRun $wps]; set ::t 100000 }
proc pathRun {wps} {
  keymatrixup 8 0xf0
  if {[llength $wps] == 0} { puts $::log "$::step pos PATHDONE me=[format %02x [peek 0xd405]],[format %02x [peek 0xd406]] area=[peek 0xd000]"; flush $::log; after time 0.05 [expr {[info exists ::ondone] ? $::ondone : {set ::t 0; finish}}]; return }
  set op [lindex $wps 0]; set arg [lindex $wps 1]; set rest [lrange $wps 2 end]
  switch $op {
    w { after time $arg [list pathRun $rest] }
    u { if {[expr $arg]} { pathRun $rest } else { after time 0.02 [list pathRun $wps] } }
    m { memlog $arg 0xe000 32; pathRun $rest }
    k { keymatrixdown 8 [lindex $::km($arg) 1]; after time [lindex $rest 0] [list pathRun [lrange $rest 1 end]] }
    default { pathLeg $op $arg $rest [peek 0xd000] -1 0 }
  }
}
proc pathLeg {axis target rest area prev still} {
  set v [peek [expr {$axis eq "x" ? 0xd405 : 0xd406}]]
  if {[peek 0xd000] != $area} { keymatrixup 8 0xf0; puts $::log "$::step pos AREACHANGE to [peek 0xd000]"; flush $::log; after time 1 {set ::t 0; finish}; return }
  if {$v == $target || ($axis eq "x" ? 0 : 0) } { keymatrixup 8 0xf0; pathRun $rest; return }
  if {$v == $prev} { incr still } else { set still 0 }
  if {$still > 300} { keymatrixup 8 0xf0; puts $::log "$::step pos STALL $axis=[format %02x $v] want [format %02x $target] me=[format %02x [peek 0xd405]],[format %02x [peek 0xd406]]"; flush $::log; set ::t 0; finish; return }
  keymatrixup 8 0xf0
  if {$axis eq "x"} { keymatrixdown 8 [expr {$v < $target ? 128 : 16}] } else { keymatrixdown 8 [expr {$v < $target ? 64 : 32}] }
  after time 0.005 [list pathLeg $axis $target $rest $area $v $still]
}
