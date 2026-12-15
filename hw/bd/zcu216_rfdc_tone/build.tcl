# Run from an empty build directory using Vivado 2025.2.
foreach arg $argv {
    if {$arg ni {--dma --rf-test --validate-only}} {
        error "Expected --dma or --rf-test, optionally with --validate-only"
    }
}
set rf_test [expr {"--rf-test" in $argv}]
set use_dma [expr {$rf_test || "--dma" in $argv}]
set validate_only [expr {"--validate-only" in $argv}]
set sources [file dirname [file normalize [info script]]]
set design [expr {$rf_test ? "rfdc_rf_test" : ($use_dma ? "rfdc_dma" : "rfdc_tone")}]
create_project $design . -part xczu49dr-ffvf1760-2-e
set_property board_part xilinx.com:zcu216:part0:2.0 [current_project]
set player [expr {$use_dma ? "waveform_player" : "tone_source"}]
add_files -norecurse [file join $sources ${player}.v]
if {$rf_test} { add_files -norecurse [file join $sources adc_capture.v] }
add_files -fileset constrs_1 -norecurse [file join $sources tone.xdc]
create_bd_design $design

set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:zynq_ultra_ps_e:3.5 ps]
apply_bd_automation -rule xilinx.com:bd_rule:zynq_ultra_ps_e \
    -config {apply_board_preset 1} $ps
set_property -dict [list CONFIG.PSU__USE__M_AXI_GP0 1 CONFIG.PSU__USE__M_AXI_GP1 0 \
    CONFIG.PSU__FPGA_PL0_ENABLE 1 CONFIG.PSU__CRL_APB__PL0_REF_CTRL__FREQMHZ 100] $ps

set rfdc [create_bd_cell -type ip -vlnv xilinx.com:ip:usp_rf_data_converter:2.6 rfdc]
set_property CONFIG.ADC_Slice00_Enable false $rfdc
# The fixed-tone and DMA modes require 4 GHz directly at DAC230 (driver tile 2).
set_property -dict [list \
    CONFIG.ADC0_Enable 0 CONFIG.ADC1_Enable 0 CONFIG.ADC2_Enable 0 CONFIG.ADC3_Enable 0 \
    CONFIG.DAC0_Enable 0 CONFIG.DAC1_Enable 0 CONFIG.DAC2_Enable 1 CONFIG.DAC3_Enable 0 \
    CONFIG.DAC2_PLL_Enable false CONFIG.DAC2_Refclk_Freq 4000.000 \
    CONFIG.DAC2_Sampling_Rate 4 CONFIG.DAC2_Fabric_Freq 250.000 \
    CONFIG.DAC2_Outclk_Freq 250.000 CONFIG.DAC_Slice20_Enable true \
    CONFIG.DAC_Slice22_Enable false CONFIG.DAC_Data_Width20 4 \
    CONFIG.DAC_Interpolation_Mode20 4 CONFIG.DAC_Coarse_Mixer_Freq20 3 \
    CONFIG.DAC_Mixer_Type20 1 CONFIG.Axiclk_Freq 100] $rfdc

if {$rf_test} {
    # CLK104's LMK supplies 500 MHz to DAC230 and ADC226. Tile PLLs
    # generate the 4 and 2 GS/s converter clocks from that reference.
    set_property -dict [list CONFIG.DAC2_PLL_Enable true CONFIG.DAC2_Refclk_Freq 500.000 \
        CONFIG.DAC_Interpolation_Mode20 8 CONFIG.DAC_Mixer_Type20 2 \
        CONFIG.DAC_NCO_Freq20 0.5] $rfdc
    set_property -dict [list CONFIG.ADC2_Enable 1 CONFIG.ADC_Slice20_Enable true \
        CONFIG.ADC2_PLL_Enable true CONFIG.ADC2_Sampling_Rate 2 \
        CONFIG.ADC2_Refclk_Freq 500.000 CONFIG.ADC2_Outclk_Freq 250.000 \
        CONFIG.ADC2_Fabric_Freq 250.000 CONFIG.ADC_Data_Width20 8 \
        CONFIG.ADC_Decimation_Mode20 1 CONFIG.ADC_Coarse_Mixer_Freq20 3 \
        CONFIG.ADC_Mixer_Type20 1] $rfdc
}

set control [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 control]
set_property CONFIG.NUM_MI [expr {$rf_test ? 4 : ($use_dma ? 3 : 2)}] $control
create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 control_reset
create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 stream_reset
set dac_buf [create_bd_cell -type ip -vlnv xilinx.com:ip:util_ds_buf:2.2 dac_buf]
set_property CONFIG.C_BUF_TYPE BUFG $dac_buf

set gpio [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 tone_gpio]
set_property -dict [list CONFIG.C_GPIO_WIDTH 1 CONFIG.C_ALL_OUTPUTS 1 \
    CONFIG.C_DOUT_DEFAULT 0x00000000 CONFIG.C_IS_DUAL 1 CONFIG.C_GPIO2_WIDTH 1 \
    CONFIG.C_ALL_INPUTS_2 1] $gpio
set readback [create_bd_cell -type ip -vlnv xilinx.com:ip:xpm_cdc_gen:1.0 readback]
set_property -dict [list CONFIG.CDC_TYPE xpm_cdc_single CONFIG.DEST_SYNC_FF 2 \
    CONFIG.INIT_SYNC_FF true CONFIG.SRC_INPUT_REG false CONFIG.WIDTH 1] $readback
create_bd_cell -type module -reference $player tone
if {$use_dma} {
    source [file join $sources dma_path.tcl]
}
if {$rf_test} { source [file join $sources rf_test.tcl] }

foreach {from to} {
    ps/M_AXI_HPM0_FPD control/S00_AXI
    control/M00_AXI rfdc/s_axi
    control/M01_AXI tone_gpio/S_AXI
    tone/m_axis rfdc/s20_axis
} {
    connect_bd_intf_net [get_bd_intf_pins $from] [get_bd_intf_pins $to]
}
foreach port {dac2_clk vout20 sysref_in} {
    make_bd_intf_pins_external -name $port [get_bd_intf_pins rfdc/$port]
}
# CLK104 SPI readback mux defaults to port 0. SPI writes use PS chip selects.
set mux [create_bd_port -dir O -from 1 -to 0 clk104_mux]
set mux_const [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 mux_select]
set_property -dict [list CONFIG.CONST_WIDTH 2 CONFIG.CONST_VAL 0] $mux_const
connect_bd_net [get_bd_pins mux_select/dout] $mux
connect_bd_net [get_bd_pins ps/pl_clk0] [get_bd_pins {
    ps/maxihpm0_fpd_aclk control/aclk control_reset/slowest_sync_clk
    rfdc/s_axi_aclk tone_gpio/s_axi_aclk readback/dest_clk
}]
connect_bd_net [get_bd_pins ps/pl_resetn0] [get_bd_pins {
    control_reset/ext_reset_in stream_reset/ext_reset_in
}]
connect_bd_net [get_bd_pins control_reset/peripheral_aresetn] [get_bd_pins {
    rfdc/s_axi_aresetn tone_gpio/s_axi_aresetn control/aresetn
}]
connect_bd_net [get_bd_pins rfdc/clk_dac2] [get_bd_pins dac_buf/BUFG_I]
connect_bd_net [get_bd_pins dac_buf/BUFG_O] [get_bd_pins {
    rfdc/s2_axis_aclk stream_reset/slowest_sync_clk tone/aclk readback/src_clk
}]
connect_bd_net [get_bd_pins stream_reset/peripheral_aresetn] [get_bd_pins {
    rfdc/s2_axis_aresetn tone/aresetn
}]
connect_bd_net [get_bd_pins tone_gpio/gpio_io_o] [get_bd_pins tone/enable]
connect_bd_net [get_bd_pins tone/active] [get_bd_pins readback/src_in]
set status_output [expr {$use_dma ? "playback_status/dout" : "readback/dest_out"}]
connect_bd_net [get_bd_pins $status_output] [get_bd_pins tone_gpio/gpio2_io_i]

assign_bd_address
validate_bd_design
save_bd_design
set bd [get_files $design.bd]
add_files -norecurse [make_wrapper -files $bd -top]
set_property top ${design}_wrapper [current_fileset]
if {$validate_only} {
    generate_target all $bd
    return
}

set jobs [expr {[info exists ::env(VIVADO_JOBS)] ? $::env(VIVADO_JOBS) : 2}]
launch_runs impl_1 -to_step write_bitstream -jobs $jobs
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {
    error "Implementation failed: [get_property STATUS [get_runs impl_1]]"
}
open_run impl_1
report_timing_summary -file timing.rpt
report_utilization -file utilization.rpt
set setup [get_timing_paths -delay_type max -max_paths 1]
set hold [get_timing_paths -delay_type min -max_paths 1]
foreach path [list $setup $hold] {
    if {[llength $path] != 1 || [get_property SLACK $path] < 0} {
        error "Implementation did not close timing. See timing.rpt."
    }
}
file copy -force $design.runs/impl_1/${design}_wrapper.bit $design.bit
file copy -force $design.gen/sources_1/bd/$design/hw_handoff/$design.hwh $design.hwh
