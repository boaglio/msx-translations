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
proc shot {n} { after time $::t "screenshot -raw $::dir/$n.png" }
set ::log [open $::dir/text.log a]
debug set_bp 0x5A06 {1} {
  puts $::log "$::step [format %.2f [machine_info time]] [format %04x [reg hl]] [format %02x [peek 0xd8d0]]"; flush $::log
}
proc finish {} {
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
  after time $::t "poke 0xd252 $::V($v); poke 0xd253 $::V($o); puts \$::log \"\$::step cmd $v $o\""
  set ::t [expr {$::t+0.3}]
  k space; w 3
}
