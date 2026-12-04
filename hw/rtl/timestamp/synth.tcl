# Out-of-context synthesis. Run from a scratch directory.
set here [file dirname [file normalize [info script]]]
read_verilog [file join $here src frame_timestamp.v]
synth_design -top frame_timestamp -part xczu49dr-ffvf1760-2-e -mode out_of_context
create_clock -period 10.000 [get_ports aclk]
report_utilization -file utilization.rpt
report_timing_summary -file timing.rpt
