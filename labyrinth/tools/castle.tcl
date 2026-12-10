# Castle front (area 15) stone mini-game. Windows (idx x y-to-stand) hit only by luck (random opening), so throw repeatedly.
# Middle goblin (idx 3, walks x 0c..e4 4px/tick) needs 5 hits: stand (78,70), throw when it reaches 40 going right or b0 going left.
set ::ctargets {{3 0x78 0x70} {1 0x78 0x70} {0 0x10 0x88} {2 0xe0 0x88} {4 0x28 0x80} {5 0xc8 0x80}}
set ::cstate move; set ::gp -1; set ::busy 0; set ::nthrow 0
proc clog {m} { puts $::log "$::step pos C $m me=[format %02x [peek 0xd405]],[format %02x [peek 0xd406]] stones=[peek 0xd282] hits=[binary encode hex [debug read_block memory 0xd32c 6]] mid=[peek 0xd33b] n=$::nthrow"; flush $::log }
proc ccmd {v o secs} { set ::busy 1; poke 0xd252 $v; if {$o >= 34} {poke 0xd254 $o} else {poke 0xd253 $o}; keymatrixdown 8 1; after time 0.1 {keymatrixup 8 1}; after time $secs {set ::busy 0} }
proc cfire {} { incr ::nthrow; ccmd 12 36 0.6 }
set ::restock 0
proc castle {n} {
  keymatrixup 8 0xf0
  if {$n <= 0} { clog TIMEOUT; set ::t 0; finish; return }
  if {$::busy} { after time 0.05 [list castle $n]; return }
  if {[llength $::ctargets] == 0} { clog ALLDONE; set ::t 0; w 2; finish; return }
  # restock with Ludo: CALL LUDO once, then (CALL ROCK, wait, TAKE ROCK) x3
  if {[peek 0xd282] == 0 && $::restock == 0} { set ::restock 1 }
  if {$::restock > 0} {
    if {[peek 0xdc86]} { after time 0.05 [list castle $n]; return }
    switch $::restock {
      1 { if {[peek 0xd370]} {set ::restock 2} else { clog "call ludo"; ccmd 7 31 3; set ::restock 2 } }
      2 { clog "call rock"; ccmd 7 21 7; set ::restock 3 }
      3 { ccmd 15 21 2.5; set ::restock 4 }
      4 { if {[peek 0xd282] >= 9} { clog restocked; set ::restock 0; set ::cstate move } else { set ::restock 2 } }
    }
    after time 0.05 [list castle [expr {$n-1}]]; return
  }
  lassign [lindex $::ctargets 0] i tx ty
  if {[peek [expr {0xd32c+$i}]]} { clog "hit $i"; set ::ctargets [lrange $::ctargets 1 end]; set ::cstate move; after time 0.05 [list castle [expr {$n-1}]]; return }
  set x [peek 0xd405]; set y [peek 0xd406]
  if {$::cstate eq "move"} {
    if {$y < $ty} { keymatrixdown 8 64 } elseif {$x != $tx} { keymatrixdown 8 [expr {$x < $tx ? 128 : 16}] } elseif {$y > $ty} { keymatrixdown 8 32 } else { set ::cstate aim; clog "at $i" }
    after time 0.01 [list castle [expr {$n-1}]]; return
  }
  if {[peek 0xdc86]} { after time 0.05 [list castle [expr {$n-1}]]; return }
  if {$i == 3} {
    set g [peek 0xd323]
    if {$::gp >= 0 && (($g > $::gp && $g == 0x40) || ($g < $::gp && $g == 0xb0))} { cfire; clog "fire mid g=[format %02x $g]" }
    set ::gp $g
  } else { cfire }
  after time 0.02 [list castle [expr {$n-1}]]
}
