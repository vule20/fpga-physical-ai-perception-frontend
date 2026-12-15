# One 2 GS/s real stream from ADC226 with its decimator bypassed.
foreach port {adc2_clk vin20} {
    make_bd_intf_pins_external -name $port [get_bd_intf_pins rfdc/$port]
}
set adc_buf [create_bd_cell -type ip -vlnv xilinx.com:ip:util_ds_buf:2.2 adc_buf]
set_property CONFIG.C_BUF_TYPE BUFG $adc_buf
create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 adc_reset
create_bd_cell -type module -reference adc_capture capture

set capture_gpio [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 capture_gpio]
set_property -dict [list CONFIG.C_GPIO_WIDTH 1 CONFIG.C_ALL_OUTPUTS 1 \
    CONFIG.C_DOUT_DEFAULT 0x00000000 CONFIG.C_IS_DUAL 1 CONFIG.C_GPIO2_WIDTH 1 \
    CONFIG.C_ALL_INPUTS_2 1] $capture_gpio
set capture_done [create_bd_cell -type ip -vlnv xilinx.com:ip:xpm_cdc_gen:1.0 capture_done]
set_property -dict [list CONFIG.CDC_TYPE xpm_cdc_single CONFIG.DEST_SYNC_FF 2 \
    CONFIG.INIT_SYNC_FF true CONFIG.SRC_INPUT_REG false CONFIG.WIDTH 1] $capture_done

set capture_ctrl [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_bram_ctrl:4.1 capture_ctrl]
set_property -dict [list CONFIG.SINGLE_PORT_BRAM 1 CONFIG.DATA_WIDTH 128 \
    CONFIG.SUPPORTS_NARROW_BURST 0] $capture_ctrl
set capture_ram [create_bd_cell -type ip -vlnv xilinx.com:ip:blk_mem_gen:8.4 capture_ram]
set_property -dict [list CONFIG.Memory_Type {True_Dual_Port_RAM} \
    CONFIG.Use_Byte_Write_Enable true CONFIG.Byte_Size 8 CONFIG.Enable_32bit_Address true \
    CONFIG.Write_Width_A 128 CONFIG.Read_Width_A 128 CONFIG.Write_Depth_A 256 \
    CONFIG.Write_Width_B 128 CONFIG.Read_Width_B 128 CONFIG.Enable_B {Use_ENB_Pin} \
    CONFIG.Register_PortB_Output_of_Memory_Primitives false \
    CONFIG.Use_RSTB_Pin false CONFIG.Assume_Synchronous_Clk false] $capture_ram

foreach {from to} {
    rfdc/m20_axis capture/s_axis
    control/M03_AXI capture_gpio/S_AXI
    memory/M02_AXI capture_ctrl/S_AXI
    capture_ctrl/BRAM_PORTA capture_ram/BRAM_PORTA
} {
    connect_bd_intf_net [get_bd_intf_pins $from] [get_bd_intf_pins $to]
}
connect_bd_net [get_bd_pins ps/pl_clk0] [get_bd_pins {
    capture_gpio/s_axi_aclk capture_done/dest_clk capture_ctrl/s_axi_aclk
}]
connect_bd_net [get_bd_pins control_reset/peripheral_aresetn] [get_bd_pins {
    capture_gpio/s_axi_aresetn capture_ctrl/s_axi_aresetn
}]
connect_bd_net [get_bd_pins adc_buf/BUFG_O] [get_bd_pins {
    rfdc/m2_axis_aclk adc_reset/slowest_sync_clk capture/aclk capture_done/src_clk capture_ram/clkb
}]
connect_bd_net [get_bd_pins adc_reset/peripheral_aresetn] [get_bd_pins {
    rfdc/m2_axis_aresetn capture/aresetn
}]
foreach {from to} {
    rfdc/clk_adc2 adc_buf/BUFG_I
    ps/pl_resetn0 adc_reset/ext_reset_in
    capture_gpio/gpio_io_o capture/arm
    capture/done capture_done/src_in
    capture_done/dest_out capture_gpio/gpio2_io_i
    capture/ram_addr capture_ram/addrb
    capture/ram_en capture_ram/enb
    capture/ram_we capture_ram/web
    capture/ram_data capture_ram/dinb
} {
    connect_bd_net [get_bd_pins $from] [get_bd_pins $to]
}
# The controller forwards the low 13 byte-address bits to the 128-bit RAM.
assign_bd_address -offset 0xA1002000 -range 8K \
    -target_address_space [get_bd_addr_spaces waveform_dma/Data] \
    [get_bd_addr_segs capture_ctrl/S_AXI/Mem0]
