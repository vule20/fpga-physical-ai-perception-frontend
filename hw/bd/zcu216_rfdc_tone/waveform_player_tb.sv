`timescale 1ns/1ps

module waveform_player_tb;
    logic clk = 0;
    always #2 clk = ~clk;
    logic reset_n = 0, enable = 0, ready = 1;
    wire active, wrapped, valid, ram_en;
    wire [31:0] addr;
    logic [63:0] ram_data;
    wire [63:0] data;
    waveform_player dut (
        .aclk(clk), .aresetn(reset_n), .enable(enable), .active(active),
        .wrapped(wrapped), .ram_addr(addr), .ram_en(ram_en), .ram_data(ram_data),
        .m_axis_tdata(data), .m_axis_tvalid(valid), .m_axis_tready(ready)
    );

    // One-cycle synchronous BRAM with different content at each address.
    function automatic logic [63:0] pattern(input int index);
        pattern = {index, ~index};
    endfunction
    always @(posedge clk)
        if (ram_en) ram_data <= pattern(int'(addr >> 3));

    int accepted = 0;
    always @(posedge clk) begin
        if (valid && ready) begin
            if (data !== (active ? pattern(accepted % 500) : 64'b0))
                $fatal(1, "Wrong sample word at beat %0d", accepted);
            if (active) accepted = accepted + 1;
        end
    end

    logic [63:0] held_data;
    initial begin
        repeat (2) @(negedge clk);
        reset_n = 1;
        repeat (4) @(negedge clk);
        if (active || wrapped || data !== 64'b0) $fatal(1, "Playback did not start muted");
        enable = 1;
        wait (accepted == 499);
        @(negedge clk);
        ready = 0;
        held_data = data;
        repeat (4) begin
            @(negedge clk);
            if (!valid || wrapped || data !== held_data) $fatal(1, "Stall lost final beat");
        end
        ready = 1;
        @(negedge clk);
        if (accepted != 500 || !wrapped) $fatal(1, "Wrap did not follow final transfer");
        wait (accepted == 1001);
        @(negedge clk);
        enable = 0;
        repeat (5) @(negedge clk);
        if (active || wrapped || data !== 64'b0) $fatal(1, "Stop did not mute");
        accepted = 0;
        enable = 1;
        wait (accepted == 4);
        @(negedge clk);
        $display("PASS: two exact periods, stalled wrap, mute and restart");
        $finish;
    end

    initial begin
        #10000;
        $fatal(1, "Timed out");
    end
endmodule
