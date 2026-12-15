module adc_capture (
    (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axis, FREQ_HZ 250000000, ASSOCIATED_RESET aresetn" *)
    input wire aclk,
    input wire aresetn,
    input wire arm,
    output reg done = 1'b0,
    input wire [127:0] s_axis_tdata,
    input wire s_axis_tvalid,
    output wire s_axis_tready,
    output wire [31:0] ram_addr,
    output wire ram_en,
    output wire [15:0] ram_we,
    output wire [127:0] ram_data
);
    (* ASYNC_REG = "TRUE" *) reg [1:0] arm_sync = 2'b00;
    reg [7:0] next_word = 8'd0;

    // Always drain the RFDC stream. Store exactly 256 beats per arm.
    assign s_axis_tready = aresetn;
    assign ram_addr = {20'b0, next_word, 4'b0};
    assign ram_en = aresetn && arm_sync[1] && s_axis_tvalid && !done;
    assign ram_we = {16{ram_en}};
    assign ram_data = s_axis_tdata;

    always @(posedge aclk) begin
        arm_sync <= {arm_sync[0], arm};
        if (!aresetn || !arm_sync[1]) begin
            done <= 1'b0;
            next_word <= 8'd0;
        end else if (!done && !s_axis_tvalid) begin
            // A capture must contain adjacent valid beats.
            next_word <= 8'd0;
        end else if (ram_en) begin
            if (&next_word)
                done <= 1'b1;
            else
                next_word <= next_word + 8'd1;
        end
    end
endmodule
