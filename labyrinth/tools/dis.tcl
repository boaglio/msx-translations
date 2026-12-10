# usage: set ::ranges {{from to file} ...} before sourcing
proc dis {from to fn} {
  set f [open $fn w]; set a $from
  while {$a < $to} {
    set r [debug disasm $a]
    set ins [string trim [lindex $r 0]]; set bytes [lrange $r 1 end]
    puts $f "[format %04X $a]  [format %-10s [join $bytes {}]] $ins"
    incr a [llength $bytes]
  }
  close $f
}
