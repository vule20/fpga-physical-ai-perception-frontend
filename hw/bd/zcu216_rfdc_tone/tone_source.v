module tone_source (
    (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF m_axis, FREQ_HZ 250000000, ASSOCIATED_RESET aresetn" *)
    input wire aclk,
    input wire aresetn,
    input wire enable,
    output reg active = 1'b0,
    output reg [63:0] m_axis_tdata = 64'b0,
    output wire m_axis_tvalid,
    input wire m_axis_tready
);
    (* ASYNC_REG = "TRUE" *) reg [1:0] enable_sync = 2'b00;
    reg [2:0] word_index = 3'd0;

    // Four signed 16-bit samples per beat, earliest sample in the LSBs.
    // round(4096 * sin(2*pi*n/5)) at 1 GS/s. Five beats repeat exactly.
    localparam [15:0] S0 = 16'sd0, S1 = 16'sd3896, S2 = 16'sd2408,
                      S3 = -16'sd2408, S4 = -16'sd3896;

    assign m_axis_tvalid = aresetn;

    always @(posedge aclk) begin
        enable_sync <= {enable_sync[0], enable};
        if (!aresetn) begin
            active <= 1'b0;
            word_index <= 3'd0;
            m_axis_tdata <= 64'b0;
        end else if (m_axis_tready) begin
            // Update both the waveform and its readback only between beats.
            active <= enable_sync[1];
            if (enable_sync[1]) begin
                case (word_index)
                    3'd0: m_axis_tdata <= {S3, S2, S1, S0};
                    3'd1: m_axis_tdata <= {S2, S1, S0, S4};
                    3'd2: m_axis_tdata <= {S1, S0, S4, S3};
                    3'd3: m_axis_tdata <= {S0, S4, S3, S2};
                    3'd4: m_axis_tdata <= {S4, S3, S2, S1};
                    default: m_axis_tdata <= 64'b0;
                endcase
                word_index <= word_index == 3'd4 ? 3'd0 : word_index + 3'd1;
            end else begin
                m_axis_tdata <= 64'b0;
                word_index <= 3'd0;
            end
        end
    end
endmodule
