# Optional out-of-context experiment only. Tested for Tcl syntax, not in Vivado.
# From the prepared add-on directory:
# vivado -mode batch -source vivado_ooc.tcl -tclargs 5.0
# 5 ns is a trial period. This does not build a board image.
set here [file dirname [file normalize [info script]]]
cd $here
set period 5.0
if {[llength $argv] > 0} {set period [lindex $argv 0]}
if {![string is double -strict $period] || $period < 2.0 || $period > 50.0} {
    error "Supply a trial period between 2 and 50 ns."
}
set part xczu3eg-sfvc784-2-i
if {[llength [get_parts -quiet $part]] != 1} {
    error "The XCZU3EG SFVC784 -2 industrial part is not installed or its name differs."
}
set out [file join $here build vivado-$period]
file mkdir $out
if {![file exists rtl/grid.mem]} {error "Run prepare.py first."}
set files [list input/gdp_tile.sv input/sparse_topk.sv rtl/group32.sv rtl/matrix.sv \
               rtl/nano_core.sv rtl/burst_read.sv rtl/nano_soc.sv rtl/nano_link.sv]
foreach f $files {if {![file exists $f]} {error "Missing $f"}}
read_verilog -sv $files
set fd [open [file join $out trial.xdc] w]
puts $fd [format {create_clock -name core -period %.5f [get_ports clk]} $period]
close $fd
read_xdc [file join $out trial.xdc]
synth_design -mode out_of_context -top nano_link -generic W=16 -part $part
report_utilization -hierarchical -file [file join $out post-synth.rpt]
opt_design
place_design
phys_opt_design
route_design
report_route_status -file [file join $out route-status.rpt]
report_timing_summary -delay_type min_max -report_unconstrained -file [file join $out timing.rpt]
report_utilization -hierarchical -file [file join $out post-route.rpt]
report_drc -file [file join $out drc.rpt]
write_checkpoint -force [file join $out nano-link-routed.dcp]
puts "Inspect routing and timing in $out. Only the core clock was constrained."
puts "This standalone block excludes board interfaces, system timing and I/O constraints."
