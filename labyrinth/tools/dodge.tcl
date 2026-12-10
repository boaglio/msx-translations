# dodge DIR STOPX n : pass the chasing goblin (pos e021:e01e, y e01f) moving DIR (1=right,-1=left).
# Collision is ignored when the vertical gap is exactly 0x18 (you at top y68, goblin at bottom y80).
# The goblin only changes height when you are at a different height, so: step down to lure it, go back up, sprint.
set ::sprint 0
proc dodge {dir stopx n} {
  keymatrixup 8 0xf0
  if {$n <= 0 || [peek 0xd40d]} { return }
  set px [expr {[peek 0xd004]*256+[peek 0xd405]}]; set py [peek 0xd406]
  set cx [expr {[peek 0xe021]*256+[peek 0xe01e]}]; set cy [peek 0xe01f]
  set dx [expr {($cx-$px)*$dir}]
  set fwd [expr {$dir > 0 ? 128 : 16}]; set back [expr {$dir > 0 ? 16 : 128}]
  if {$dx < -0x18} { set ::sprint 2 }
  if {$::sprint == 2} {
     if {($stopx-$px)*$dir > 0} { keymatrixdown 8 $fwd } else { puts $::log "$::step pos DONE p=[format %03x $px] c=[format %03x $cx]"; if {[info exists ::ondone]} { eval $::ondone }; return }
     if {$py > 0x68} { keymatrixdown 8 32 }
  } elseif {$::sprint == 1 || ($cy >= 0x7c && $py == 0x68 && $dx < 0x60)} { set ::sprint 1; keymatrixdown 8 $fwd
  } else {
     if {$dx < 0x30} { keymatrixdown 8 $back }
     if {$cy <= 0x6c} { if {$py < 0x78} { keymatrixdown 8 64 } } else { if {$py > 0x68} { keymatrixdown 8 32 } }
  }
  puts $::log "$::step pos D p=[format %03x $px],[format %02x $py] c=[format %03x $cx],[format %02x $cy] s=$::sprint"
  after time 0.04 "dodge $dir $stopx [expr {$n-1}]"
}
