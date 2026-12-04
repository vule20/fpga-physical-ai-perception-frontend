# Insert resize into the DMA stream while keeping the memory path at 100 MHz.
proc add_resize_path {ps control use_replay_controls} {
    set_property -dict [list CONFIG.PSU__FPGA_PL1_ENABLE 1 \
        CONFIG.PSU__CRL_APB__PL1_REF_CTRL__SRCSEL IOPLL \
        CONFIG.PSU__CRL_APB__PL1_REF_CTRL__FREQMHZ 300] $ps
    set control_ports [expr {$use_replay_controls ? 5 : 2}]
    set_property -dict [list CONFIG.NUM_MI $control_ports CONFIG.NUM_CLKS 2] $control
    create_bd_cell -type ip -vlnv vule20:hls:resize_top:1.0 resize
    create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 resize_reset
    foreach name {resize_input_cdc resize_output_cdc} {
        set converter [create_bd_cell -type ip -vlnv xilinx.com:ip:axis_clock_converter:1.1 $name]
        set_property CONFIG.IS_ACLK_ASYNC 1 $converter
    }

    foreach {from to} {
        control/M01_AXI resize/s_axi_control
        resize_input_cdc/M_AXIS resize/input_r
        resize/output_r resize_output_cdc/S_AXIS
    } {
        connect_bd_intf_net [get_bd_intf_pins $from] [get_bd_intf_pins $to]
    }
    if {$use_replay_controls} {
        add_replay_controls
    } else {
        connect_bd_intf_net [get_bd_intf_pins dma/M_AXIS_MM2S] [get_bd_intf_pins resize_input_cdc/S_AXIS]
        connect_bd_intf_net [get_bd_intf_pins resize_output_cdc/M_AXIS] [get_bd_intf_pins dma/S_AXIS_S2MM]
    }
    connect_bd_net [get_bd_pins ps/pl_clk0] \
        [get_bd_pins {resize_input_cdc/s_axis_aclk resize_output_cdc/m_axis_aclk}]
    connect_bd_net [get_bd_pins ps/pl_clk1] [get_bd_pins {
        control/aclk1 resize/ap_clk resize_reset/slowest_sync_clk
        resize_input_cdc/m_axis_aclk resize_output_cdc/s_axis_aclk
    }]
    connect_bd_net [get_bd_pins ps/pl_resetn0] [get_bd_pins resize_reset/ext_reset_in]
    connect_bd_net [get_bd_pins reset/peripheral_aresetn] \
        [get_bd_pins {resize_input_cdc/s_axis_aresetn resize_output_cdc/m_axis_aresetn}]
    connect_bd_net [get_bd_pins resize_reset/peripheral_aresetn] \
        [get_bd_pins {resize/ap_rst_n resize_input_cdc/m_axis_aresetn resize_output_cdc/s_axis_aresetn}]
}
