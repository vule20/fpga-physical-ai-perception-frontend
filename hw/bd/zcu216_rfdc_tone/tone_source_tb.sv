`timescale 1ns/1ps

module tone_source_tb;
    logic clk = 0;
    always #2 clk = ~clk;
    logic reset_n = 0, enable = 0, ready = 1;
    wire active, valid;
    wire [63:0] data;
    tone_source dut (
        .aclk(clk), .aresetn(reset_n), .enable(enable), .active(active),
        .m_axis_tdata(data), .m_axis_tvalid(valid), .m_axis_tready(ready)
    );

    integer sample_index = 0;
    integer observed;
    integer expected;
    always @(posedge clk) begin
        if (reset_n && valid && ready) begin
            for (integer lane = 0; lane < 4; lane = lane + 1) begin
                observed = int'($signed(data[16*lane +: 16]));
                expected = active
                    ? int'(4096.0 * $sin(6.283185307179586 * (sample_index % 5) / 5))
                    : 0;
                if (observed != expected)
                    $fatal(1, "sample %0d: expected %0d, got %0d",
                           sample_index, expected, observed);
                if (active) sample_index = sample_index + 1;
            end
        end
    end

    logic [63:0] stalled_data;
    initial begin
        repeat (2) @(negedge clk);
        if (valid || active) $fatal(1, "Stream did not reset");
        reset_n = 1;
        repeat (4) @(negedge clk);
        if (active || data != 0) $fatal(1, "Playback was enabled by default");
        enable = 1;
        wait (active);
        @(negedge clk);
        repeat (10) @(negedge clk);

        ready = 0;
        stalled_data = data;
        enable = 0;
        repeat (5) begin
            @(negedge clk);
            if (!valid || !active || data != stalled_data)
                $fatal(1, "Backpressure changed the pending beat");
        end
        ready = 1;
        repeat (4) @(negedge clk);
        if (active || data != 0) $fatal(1, "Playback did not mute");

        sample_index = 0;
        enable = 1;
        wait (active);
        @(negedge clk);
        repeat (10) @(negedge clk);
        if (sample_index != 40) $fatal(1, "Expected 40 samples after restart");
        $display("PASS: exact sine samples, mute, stall and phase restart");
        $finish;
    end

    initial begin
        #1000;
        $fatal(1, "Timed out");
    end
endmodule
