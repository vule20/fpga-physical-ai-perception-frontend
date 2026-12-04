# Run in an empty build directory with Vivado 2025.2 and the ZCU216 board files.
if {$argc != 0 && $argv ne {--validate-only}} {
    error "Expected no Tcl arguments or --validate-only"
}
set use_resize [info exists ::env(RESIZE_IP_REPO)]
set use_replay_controls [expr {[info exists ::env(REPLAY_CONTROLS)] && $::env(REPLAY_CONTROLS) eq "1"}]
if {$use_replay_controls && !$use_resize} { error "Replay controls require RESIZE_IP_REPO" }
set design [expr {$use_resize ? "replay_resize" : "replay_loopback"}]
if {$use_replay_controls} { set design replay_controlled }
create_project $design . -part xczu49dr-ffvf1760-2-e
set_property board_part xilinx.com:zcu216:part0:2.0 [current_project]
if {$use_resize} {
    set_property ip_repo_paths [file normalize $::env(RESIZE_IP_REPO)] [current_project]
    update_ip_catalog
}
create_bd_design $design

set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:zynq_ultra_ps_e:3.5 ps]
apply_bd_automation -rule xilinx.com:bd_rule:zynq_ultra_ps_e \
    -config {apply_board_preset 1} $ps
set_property -dict [list CONFIG.PSU__USE__M_AXI_GP0 1 CONFIG.PSU__USE__M_AXI_GP1 0 \
    CONFIG.PSU__USE__S_AXI_GP2 1 CONFIG.PSU__FPGA_PL0_ENABLE 1 \
    CONFIG.PSU__CRL_APB__PL0_REF_CTRL__FREQMHZ 100] $ps

set dma [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:7.1 dma]
set_property -dict [list CONFIG.c_include_sg 0 CONFIG.c_sg_length_width 23 \
    CONFIG.c_addr_width 40 CONFIG.c_m_axi_mm2s_data_width 64 \
    CONFIG.c_m_axi_s2mm_data_width 64 CONFIG.c_m_axis_mm2s_tdata_width 64 \
    CONFIG.c_s_axis_s2mm_tdata_width 64] $dma
set control [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 control]
set_property -dict [list CONFIG.NUM_SI 1 CONFIG.NUM_MI 1] $control
set memory [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 memory]
set_property -dict [list CONFIG.NUM_SI 2 CONFIG.NUM_MI 1] $memory
set reset [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 reset]

foreach {from to} {
    ps/M_AXI_HPM0_FPD control/S00_AXI
    control/M00_AXI dma/S_AXI_LITE
    dma/M_AXI_MM2S memory/S00_AXI
    dma/M_AXI_S2MM memory/S01_AXI
    memory/M00_AXI ps/S_AXI_HP0_FPD
} {
    connect_bd_intf_net [get_bd_intf_pins $from] [get_bd_intf_pins $to]
}
if {$use_resize} {
    set scripts [file dirname [file normalize [info script]]]
    source [file join $scripts resize_path.tcl]
    if {$use_replay_controls} { source [file join $scripts replay_controls.tcl] }
    add_resize_path $ps $control $use_replay_controls
} else {
    connect_bd_intf_net [get_bd_intf_pins dma/M_AXIS_MM2S] [get_bd_intf_pins dma/S_AXIS_S2MM]
}
connect_bd_net [get_bd_pins ps/pl_clk0] [get_bd_pins {
    ps/maxihpm0_fpd_aclk ps/saxihp0_fpd_aclk dma/s_axi_lite_aclk
    dma/m_axi_mm2s_aclk dma/m_axi_s2mm_aclk control/aclk memory/aclk reset/slowest_sync_clk
}]
connect_bd_net [get_bd_pins ps/pl_resetn0] [get_bd_pins reset/ext_reset_in]
connect_bd_net [get_bd_pins reset/peripheral_aresetn] \
    [get_bd_pins {dma/axi_resetn control/aresetn memory/aresetn}]
assign_bd_address
validate_bd_design
save_bd_design

set bd [get_files $design.bd]
add_files -norecurse [make_wrapper -files $bd -top]
set_property top ${design}_wrapper [current_fileset]
if {$argv eq {--validate-only}} {
    generate_target all $bd
    return
}
set jobs [expr {[info exists ::env(VIVADO_JOBS)] ? $::env(VIVADO_JOBS) : 6}]
launch_runs impl_1 -to_step write_bitstream -jobs $jobs
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {
    error "Implementation failed: [get_property STATUS [get_runs impl_1]]"
}
open_run impl_1
report_timing_summary -file timing.rpt
report_utilization -file utilization.rpt
file copy -force $design.runs/impl_1/${design}_wrapper.bit $design.bit
set handoff [glob -nocomplain $design.gen/sources_1/bd/$design/hw_handoff/$design.hwh]
if {[llength $handoff] != 1} { error "Expected one PYNQ hardware handoff file" }
file copy -force [lindex $handoff 0] $design.hwh
