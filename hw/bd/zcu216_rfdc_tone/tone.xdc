# CLK104 SPI readback mux pins from AMD's ZCU216 RFSoC-MTS design.
set_property PACKAGE_PIN C11 [get_ports {clk104_mux[0]}]
set_property PACKAGE_PIN B12 [get_ports {clk104_mux[1]}]
set_property IOSTANDARD LVCMOS12 [get_ports {clk104_mux[*]}]
