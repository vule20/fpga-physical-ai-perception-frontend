# Add a processor-owned AXI-Lite register page and frame routing at 100 MHz.
proc add_replay_controls {} {
    set route [create_bd_cell -type ip -vlnv xilinx.com:ip:axis_switch:1.1 replay_route]
    set_property -dict [list CONFIG.NUM_SI 2 CONFIG.NUM_MI 2 CONFIG.ROUTING_MODE 1] $route
    set page [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_bram_ctrl:4.1 replay_regs]
    set_property -dict [list CONFIG.PROTOCOL AXI4LITE CONFIG.SINGLE_PORT_BRAM 1] $page
    set memory [create_bd_cell -type ip -vlnv xilinx.com:ip:blk_mem_gen:8.4 replay_page]
    set_property -dict [list CONFIG.use_bram_block BRAM_Controller \
        CONFIG.Memory_Type Single_Port_RAM] $memory

    foreach {from to} {
        control/M02_AXI replay_route/S_AXI_CTRL
        control/M03_AXI replay_regs/S_AXI
        replay_regs/BRAM_PORTA replay_page/BRAM_PORTA
        dma/M_AXIS_MM2S replay_route/S00_AXIS
        resize_output_cdc/M_AXIS replay_route/S01_AXIS
        replay_route/M00_AXIS dma/S_AXIS_S2MM
        replay_route/M01_AXIS resize_input_cdc/S_AXIS
    } {
        connect_bd_intf_net [get_bd_intf_pins $from] [get_bd_intf_pins $to]
    }
    connect_bd_net [get_bd_pins ps/pl_clk0] \
        [get_bd_pins {replay_route/aclk replay_route/s_axi_ctrl_aclk replay_regs/s_axi_aclk}]
    connect_bd_net [get_bd_pins reset/peripheral_aresetn] \
        [get_bd_pins {replay_route/aresetn replay_route/s_axi_ctrl_aresetn replay_regs/s_axi_aresetn}]
}
