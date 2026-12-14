# Run from a scratch build directory after generating a fixture with ref/.
set here [file dirname [file normalize [info script]]]
if {![info exists ::env(MASK_PACKER_REFERENCE)]} {
    error "Set MASK_PACKER_REFERENCE before running HLS"
}
set reference [file normalize $::env(MASK_PACKER_REFERENCE)]
foreach {name default} {
    MASK_PACKER_FRAMES 6
    MASK_PACKER_HLS_PART xczu49dr-ffvf1760-2-e
    MASK_PACKER_HLS_CLOCK_NS 3.333333
    MASK_PACKER_COSIM 0
} {
    if {![info exists ::env($name)]} { set ::env($name) $default }
}
set files {}
foreach name {decisions.bin selected.rgb expected.bin sizes.txt} {
    lappend files [file join $reference $name]
}

open_project -reset mask_packer_hls
set_top mask_packer_top
add_files [file join $here src mask_packer.cpp]
add_files -tb [file join $here tb mask_packer_tb.cpp]
open_solution -reset solution -flow_target vivado
set_part $::env(MASK_PACKER_HLS_PART)
create_clock -period $::env(MASK_PACKER_HLS_CLOCK_NS) -name default
csim_design -O -argv [concat $files $::env(MASK_PACKER_FRAMES)]
csynth_design
if {$::env(MASK_PACKER_COSIM) eq "1"} {
    cosim_design -O -rtl verilog -user_stall [file join $here tb cosim_stalls.json] \
        -argv [concat $files [expr {min(6, $::env(MASK_PACKER_FRAMES))}]]
}
exit
