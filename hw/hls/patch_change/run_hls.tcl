# Run from a scratch build directory after generating a fixture with ref/.
set here [file dirname [file normalize [info script]]]
if {![info exists ::env(PATCH_CHANGE_REFERENCE)]} {
    error "Set PATCH_CHANGE_REFERENCE before running HLS"
}
set reference [file normalize $::env(PATCH_CHANGE_REFERENCE)]
foreach {name default} {
    PATCH_CHANGE_FRAMES 6
    PATCH_CHANGE_THRESHOLD 4
    PATCH_CHANGE_REFRESH 30
    PATCH_CHANGE_HLS_PART xczu49dr-ffvf1760-2-e
    PATCH_CHANGE_HLS_CLOCK_NS 3.333333
    PATCH_CHANGE_CSIM_ONLY 0
    PATCH_CHANGE_COSIM 0
} {
    if {![info exists ::env($name)]} { set ::env($name) $default }
}
set files [list [file join $reference input.rgb] [file join $reference decisions.bin] \
                [file join $reference selected.rgb]]
set settings [list $::env(PATCH_CHANGE_THRESHOLD) $::env(PATCH_CHANGE_REFRESH)]

open_project -reset patch_change_hls
set_top patch_change_top
add_files [file join $here src patch_change.cpp]
add_files -tb [file join $here tb patch_change_tb.cpp]
open_solution -reset solution -flow_target vivado
set_part $::env(PATCH_CHANGE_HLS_PART)
create_clock -period $::env(PATCH_CHANGE_HLS_CLOCK_NS) -name default
csim_design -O -argv [concat $files $::env(PATCH_CHANGE_FRAMES) $settings]
if {$::env(PATCH_CHANGE_CSIM_ONLY) ne "1"} {
    csynth_design
    if {$::env(PATCH_CHANGE_COSIM) eq "1"} {
        cosim_design -O -rtl verilog -user_stall [file join $here tb cosim_stalls.json] \
            -argv [concat $files [expr {min(4, $::env(PATCH_CHANGE_FRAMES))}] $settings]
    }
}
exit
