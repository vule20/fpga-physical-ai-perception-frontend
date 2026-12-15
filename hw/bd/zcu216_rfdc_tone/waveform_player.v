module waveform_player (
    (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF m_axis, FREQ_HZ 250000000, ASSOCIATED_RESET aresetn" *)
    input wire aclk,
    input wire aresetn,
    input wire enable,
    output reg active = 1'b0,
    output reg wrapped = 1'b0,
    output wire [31:0] ram_addr,
    output wire ram_en,
    input wire [63:0] ram_data,
    output wire [63:0] m_axis_tdata,
    output wire m_axis_tvalid,
    input wire m_axis_tready
);
    (* ASYNC_REG = "TRUE" *) reg [1:0] enable_sync = 2'b00;
    // 500 beats = 2,000 samples, an integer number of cycles at 200 MHz.
    localparam [8:0] LAST_WORD = 9'd499;
    reg [8:0] next_word = 9'd0;

    assign ram_addr = {20'b0, next_word, 3'b0};
    assign ram_en = aresetn && enable_sync[1] && m_axis_tready;
    // BRAM's one-cycle synchronous output holds its value under backpressure.
    assign m_axis_tvalid = aresetn;
    assign m_axis_tdata = active ? ram_data : 64'b0;

    always @(posedge aclk) begin
        enable_sync <= {enable_sync[0], enable};
        if (!aresetn) begin
            active <= 1'b0;
            wrapped <= 1'b0;
            next_word <= 9'd0;
        end else if (m_axis_tready) begin
            active <= enable_sync[1];
            if (enable_sync[1]) begin
                if (active && next_word == 9'd0)
                    wrapped <= 1'b1;
                next_word <= next_word == LAST_WORD ? 9'd0 : next_word + 9'd1;
            end else begin
                wrapped <= 1'b0;
                next_word <= 9'd0;
            end
        end
    end
endmodule
