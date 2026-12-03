# Run from a scratch build directory. Inputs and reference outputs live outside Git.
set here [file dirname [file normalize [info script]]]
foreach setting {VITIS_VISION_INCLUDE RESIZE_REFERENCE} {
    if {![info exists ::env($setting)]} { error "Set $setting before running HLS" }
}
set vision [file normalize $::env(VITIS_VISION_INCLUDE)]
set reference [file normalize $::env(RESIZE_REFERENCE)]
set frames 20
if {[info exists ::env(RESIZE_FRAMES)]} { set frames $::env(RESIZE_FRAMES) }
set part xczu49dr-ffvf1760-2-e
if {[info exists ::env(RESIZE_HLS_PART)]} { set part $::env(RESIZE_HLS_PART) }
set period_ns 3.333333
if {[info exists ::env(RESIZE_HLS_CLOCK_NS)]} { set period_ns $::env(RESIZE_HLS_CLOCK_NS) }
set input [file join $reference input.rgb]
set expected [file join $reference expected.rgb]

open_project -reset resize_hls
set_top resize_top
add_files [file join $here src resize.cpp] -cflags "-I$vision"
add_files -tb [file join $here tb resize_tb.cpp]
open_solution -reset solution -flow_target vivado
set_part $part
create_clock -period $period_ns -name default
csim_design -O -argv [list $input $expected $frames]
csynth_design
if {[info exists ::env(RESIZE_COSIM)] && $::env(RESIZE_COSIM) eq "1"} {
    cosim_design -O -rtl verilog -random_stall -argv [list $input $expected [expr {min(2, $frames)}]]
}
exit
