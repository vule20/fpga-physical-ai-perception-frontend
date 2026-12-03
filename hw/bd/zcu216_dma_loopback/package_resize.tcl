# Package the synthesized solution produced by hw/hls/resize/run_hls.tcl.
open_project [file normalize $::env(RESIZE_HLS_PROJECT)]
open_solution solution
export_design -format ip_catalog -vendor vule20 -library hls -version 1.0 \
    -output [file normalize $::env(RESIZE_IP_ZIP)]
exit
