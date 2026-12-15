# Called by build.tcl after creation of the base RFDC design and waveform player.
set_property CONFIG.PSU__USE__S_AXI_GP2 1 $ps
set cdma [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_cdma:4.1 waveform_dma]
set_property -dict [list CONFIG.C_INCLUDE_SG 0 CONFIG.C_ADDR_WIDTH 40 \
    CONFIG.C_M_AXI_DATA_WIDTH 64] $cdma
set memory [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 memory]
set_property CONFIG.NUM_MI [expr {$rf_test ? 3 : 2}] $memory
set ram_ctrl [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_bram_ctrl:4.1 ram_ctrl]
set_property -dict [list CONFIG.SINGLE_PORT_BRAM 1 CONFIG.DATA_WIDTH 64 \
    CONFIG.SUPPORTS_NARROW_BURST 0] $ram_ctrl
set ram [create_bd_cell -type ip -vlnv xilinx.com:ip:blk_mem_gen:8.4 waveform_ram]
set_property -dict [list CONFIG.Memory_Type {True_Dual_Port_RAM} \
    CONFIG.Use_Byte_Write_Enable true CONFIG.Byte_Size 8 CONFIG.Enable_32bit_Address true \
    CONFIG.Write_Width_A 64 CONFIG.Read_Width_A 64 CONFIG.Write_Depth_A 512 \
    CONFIG.Write_Width_B 64 CONFIG.Read_Width_B 64 CONFIG.Enable_B {Use_ENB_Pin} \
    CONFIG.Register_PortB_Output_of_Memory_Primitives false \
    CONFIG.Use_RSTB_Pin false CONFIG.Assume_Synchronous_Clk false] $ram

foreach {from to} {
    control/M02_AXI waveform_dma/S_AXI_LITE
    waveform_dma/M_AXI memory/S00_AXI
    memory/M00_AXI ps/S_AXI_HP0_FPD
    memory/M01_AXI ram_ctrl/S_AXI
    ram_ctrl/BRAM_PORTA waveform_ram/BRAM_PORTA
} {
    connect_bd_intf_net [get_bd_intf_pins $from] [get_bd_intf_pins $to]
}
connect_bd_net [get_bd_pins ps/pl_clk0] [get_bd_pins {
    waveform_dma/s_axi_lite_aclk waveform_dma/m_axi_aclk
    memory/aclk ps/saxihp0_fpd_aclk ram_ctrl/s_axi_aclk
}]
connect_bd_net [get_bd_pins control_reset/peripheral_aresetn] [get_bd_pins {
    waveform_dma/s_axi_lite_aresetn memory/aresetn ram_ctrl/s_axi_aresetn
}]
connect_bd_net [get_bd_pins dac_buf/BUFG_O] [get_bd_pins waveform_ram/clkb]
foreach {from to} {
    tone/ram_addr waveform_ram/addrb
    tone/ram_en waveform_ram/enb
    waveform_ram/doutb tone/ram_data
} {
    connect_bd_net [get_bd_pins $from] [get_bd_pins $to]
}

# Readback channel bit 0 is active. Bit 1 indicates a complete period accepted.
set_property CONFIG.C_GPIO2_WIDTH 2 $gpio
set wrapped_cdc [create_bd_cell -type ip -vlnv xilinx.com:ip:xpm_cdc_gen:1.0 wrapped_cdc]
set_property -dict [list CONFIG.CDC_TYPE xpm_cdc_single CONFIG.DEST_SYNC_FF 2 \
    CONFIG.INIT_SYNC_FF true CONFIG.SRC_INPUT_REG false CONFIG.WIDTH 1] $wrapped_cdc
set status [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconcat:2.1 playback_status]
foreach {from to} {
    ps/pl_clk0 wrapped_cdc/dest_clk
    dac_buf/BUFG_O wrapped_cdc/src_clk
    tone/wrapped wrapped_cdc/src_in
    wrapped_cdc/dest_out playback_status/In1
    readback/dest_out playback_status/In0
} {
    connect_bd_net [get_bd_pins $from] [get_bd_pins $to]
}
assign_bd_address -offset 0xA1000000 -range 4K \
    -target_address_space [get_bd_addr_spaces waveform_dma/Data] \
    [get_bd_addr_segs ram_ctrl/S_AXI/Mem0]
