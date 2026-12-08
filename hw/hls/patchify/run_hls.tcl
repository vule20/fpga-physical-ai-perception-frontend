# Run from a scratch build directory. Generate the reference with ref/ first.
set here [file dirname [file normalize [info script]]]
if {![info exists ::env(PATCHIFY_REFERENCE)]} { error "Set PATCHIFY_REFERENCE before running HLS" }
set reference [file normalize $::env(PATCHIFY_REFERENCE)]
set frames 1
if {[info exists ::env(PATCHIFY_FRAMES)]} { set frames $::env(PATCHIFY_FRAMES) }
set part xczu49dr-ffvf1760-2-e
if {[info exists ::env(PATCHIFY_HLS_PART)]} { set part $::env(PATCHIFY_HLS_PART) }
set period_ns 3.333333
if {[info exists ::env(PATCHIFY_HLS_CLOCK_NS)]} { set period_ns $::env(PATCHIFY_HLS_CLOCK_NS) }
set input [file join $reference input.rgb]
set expected [file join $reference expected.rgb]

open_project -reset patchify_hls
set_top patchify_top
add_files [file join $here src patchify.cpp]
add_files -tb [file join $here tb patchify_tb.cpp]
open_solution -reset solution -flow_target vivado
set_part $part
create_clock -period $period_ns -name default
csim_design -O -argv [list $input $expected $frames]
csynth_design
if {[info exists ::env(PATCHIFY_COSIM)] && $::env(PATCHIFY_COSIM) eq "1"} {
    cosim_design -O -rtl verilog -user_stall [file join $here tb cosim_stalls.json] \
        -argv [list $input $expected [expr {min(2, $frames)}]]
}
exit
