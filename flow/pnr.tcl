# Floorplan, placement, clock tree, routing and extraction for SkyWater 130 nm.
# The step order and the technology settings follow test/flow.tcl of OpenROAD (BSD-3-Clause).

proc step {name} {
  puts "== $name at [clock seconds]"
}

set metrics {}
proc metric {name value} {
  lappend ::metrics "  \"$name\": $value"
}

step libraries
read_lef $::env(TECH_LEF)
read_lef $::env(CELL_LEF)
read_liberty $::env(LIB)
read_verilog $::env(NETLIST)
link_design $::env(TOP)

set period [expr {$::env(CLOCK_PS) / 1000.0}]
create_clock -name clk -period $period [get_ports $::env(CLOCK_PORT)]
set data_inputs [all_inputs -no_clocks]
set_input_delay [expr {$period * 0.2}] -clock clk $data_inputs
set_output_delay [expr {$period * 0.2}] -clock clk [all_outputs]
set_driving_cell -lib_cell sky130_fd_sc_hd__buf_2 $data_inputs
set_load 0.02 [all_outputs]
set_dont_use {sky130_fd_sc_hd__probe* sky130_fd_sc_hd__lpflow_*}
set_thread_count $::env(THREADS)

step floorplan
initialize_floorplan -site unithd -utilization $::env(UTILISATION) -aspect_ratio 1 -core_space 10
source $::env(TRACKS)
remove_buffers
tapcell -distance 14 -tapcell_master sky130_fd_sc_hd__tapvpwrvgnd_1
source $::env(PDN)
pdngen

step placement
foreach layer {met1 met2 met3 met4 met5} {
  set_global_routing_layer_adjustment $layer 0.4
}
set_routing_layers -signal met1-met5 -clock met3-met5
source $::env(RC)
set_wire_rc -signal -layer met2
set_wire_rc -clock -layer met5
global_placement -skip_io -density 0.6 -pad_left 2 -pad_right 2
place_pins -hor_layers met3 -ver_layers met2
global_placement -routability_driven -density 0.6 -pad_left 2 -pad_right 2
estimate_parasitics -placement
repair_design
repair_tie_fanout -separation 5 sky130_fd_sc_hd__conb_1/LO
repair_tie_fanout -separation 5 sky130_fd_sc_hd__conb_1/HI
set_placement_padding -global -left 1 -right 1
detailed_placement

step clock-tree
repair_clock_inverters
clock_tree_synthesis -root_buf sky130_fd_sc_hd__clkbuf_4 -buf_list sky130_fd_sc_hd__clkbuf_4 \
  -sink_clustering_enable -sink_clustering_max_diameter 100
repair_clock_nets
detailed_placement
set_propagated_clock [all_clocks]
estimate_parasitics -placement
# The final wires are slower than the estimate, so the repair keeps a margin
repair_timing -skip_gate_cloning -setup_margin 0.5
detailed_placement
metric utilisation_percent [format %.1f [expr {[rsz::utilization] * 100}]]

step global-route
pin_access
global_route -congestion_iterations 100
repair_antennas -iterations 5

step detailed-route
detailed_route -no_pin_access -verbose 0
# Diodes close to the gates need the gaps that the padding keeps free
set_placement_padding -global -left 0 -right 0
# New diodes have no wires, so each repair needs a new route
for {set i 0} {$i < 5 && [check_antennas]} {incr i} {
  repair_antennas -iterations 1
  detailed_route -no_pin_access -verbose 0
}
check_antennas
if {![design_is_routed]} {
  error "The design has nets with no route"
}
set route_violations [detailed_route_num_drvs]
set antenna_violations [ant::antenna_violation_count]

step finish
filler_placement sky130_fd_sc_hd__fill_*
check_placement -verbose
global_connect
check_power_grid -net VDD -dont_require_terminals
check_power_grid -net VSS -dont_require_terminals
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $::env(RCX)
write_spef $::env(SPEF)
# The date is the only difference between two builds
set in [open $::env(SPEF)]
set spef [regsub -line {^\*DATE .*$} [read $in] {*DATE "none"}]
close $in
set out [open $::env(SPEF) w]
puts -nonewline $out $spef
close $out
read_spef $::env(SPEF)
write_def $::env(DEF)
write_verilog -remove_cells sky130_fd_sc_hd__fill_* $::env(NETLIST_OUT)

report_checks -path_delay max -format full_clock_expanded -digits 3 > $::env(TIMING)
report_checks -path_delay min -format full_clock_expanded -digits 3 >> $::env(TIMING)
report_design_area
report_power

set setup_slack [sta::worst_slack -max]
metric cell_area_um2 [format %.0f [sta::format_area [rsz::design_area] 0]]
metric setup_slack_ns [format %.3f $setup_slack]
metric hold_slack_ns [format %.3f [sta::worst_slack -min]]
metric clock_ns [format %.3f $period]
metric max_clock_mhz [format %.1f [expr {1000.0 / ($period - $setup_slack)}]]
metric route_violations $route_violations
metric antenna_violations $antenna_violations
set out [open $::env(METRICS) w]
puts $out "{\n[join $metrics ",\n"]\n}"
close $out
