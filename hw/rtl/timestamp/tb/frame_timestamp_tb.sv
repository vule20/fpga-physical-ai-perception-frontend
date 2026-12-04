// Self-checking testbench. A reference model counts cycles and notes the first
// beat of every frame; the registers are read back and compared with it.
`timescale 1ns / 1ps

module frame_timestamp_tb;
    logic aclk = 0;
    logic aresetn = 0;
    always #5 aclk = !aclk;

    logic [63:0] s_tdata = 0, m_tdata;
    logic [7:0]  s_tkeep = '1, m_tkeep;
    logic        s_tlast = 0, s_tvalid = 0, s_tready, m_tlast, m_tvalid, m_tready = 0;
    logic [11:0] awaddr = 0, araddr = 0;
    logic        awvalid = 0, wvalid = 0, bready = 0, arvalid = 0, rready = 0;
    logic        awready, wready, bvalid, arready, rvalid;
    logic [31:0] wdata = 0, rdata;
    logic [3:0]  wstrb = '1;
    logic [1:0]  bresp, rresp;

    frame_timestamp dut (
        .aclk, .aresetn,
        .s_axis_tdata(s_tdata), .s_axis_tkeep(s_tkeep), .s_axis_tlast(s_tlast),
        .s_axis_tvalid(s_tvalid), .s_axis_tready(s_tready),
        .m_axis_tdata(m_tdata), .m_axis_tkeep(m_tkeep), .m_axis_tlast(m_tlast),
        .m_axis_tvalid(m_tvalid), .m_axis_tready(m_tready),
        .s_axi_awaddr(awaddr), .s_axi_awvalid(awvalid), .s_axi_awready(awready),
        .s_axi_wdata(wdata), .s_axi_wstrb(wstrb), .s_axi_wvalid(wvalid), .s_axi_wready(wready),
        .s_axi_bresp(bresp), .s_axi_bvalid(bvalid), .s_axi_bready(bready),
        .s_axi_araddr(araddr), .s_axi_arvalid(arvalid), .s_axi_arready(arready),
        .s_axi_rdata(rdata), .s_axi_rresp(rresp), .s_axi_rvalid(rvalid), .s_axi_rready(rready)
    );

    int errors = 0, checks = 0;
    task automatic check(input logic ok, input string what);
        checks++;
        if (!ok) begin errors++; $display("FAIL: %s at %0t", what, $time); end
    endtask

    // Reference model, from the interface alone.
    longint unsigned cycles = 0, expected_capture = 0;
    int unsigned     expected_frames = 0, beats_out = 0;
    bit              expect_first = 1;
    always @(posedge aclk) begin
        if (!aresetn) begin
            cycles <= 0; expected_frames <= 0; expected_capture <= 0; expect_first <= 1;
        end else begin
            cycles <= cycles + 1;
            if (s_tvalid && s_tready) begin
                beats_out <= beats_out + 1;
                if (expect_first) begin
                    expected_capture <= cycles * 10;
                    expected_frames  <= expected_frames + 1;
                end
                expect_first <= s_tlast;
            end
        end
    end

    // The stream must pass through unchanged.
    always @(posedge aclk) if (aresetn) begin
        check(m_tvalid === s_tvalid && s_tready === m_tready && m_tdata === s_tdata
              && m_tlast === s_tlast && m_tkeep === s_tkeep, "stream pass-through");
    end

    bit random_stall = 0;
    always @(negedge aclk) m_tready <= random_stall ? ($urandom_range(0, 3) == 0) : 1'b1;

    task automatic send_frame(input int beats, input bit gaps);
        for (int i = 0; i < beats; i++) begin
            if (gaps) repeat ($urandom_range(0, 3)) @(negedge aclk);
            s_tvalid = 1; s_tdata = {$urandom, $urandom}; s_tlast = (i == beats - 1);
            do @(posedge aclk); while (!s_tready);
            @(negedge aclk);
            s_tvalid = 0; s_tlast = 0;
        end
    endtask

    task automatic read(input int offset, output logic [31:0] value);
        @(negedge aclk); araddr = offset; arvalid = 1;
        do @(posedge aclk); while (!arready);
        @(negedge aclk); arvalid = 0;
        repeat ($urandom_range(0, 2)) @(negedge aclk);
        check(rvalid === 1'b1 && rresp === 2'b00, "read response held");
        value = rdata; rready = 1;
        @(negedge aclk); rready = 0;
    endtask

    task automatic read64(input int offset, output logic [63:0] value);
        read(offset, value[31:0]);
        read(offset + 4, value[63:32]);
    endtask

    task automatic check_capture(input string what);
        logic [63:0] value; logic [31:0] frames;
        read64('h10, value); read('h18, frames);
        check(value === expected_capture, {what, ": capture time"});
        check(frames === expected_frames, {what, ": frame count"});
    endtask

    logic [31:0] word;
    logic [63:0] first, second;
    longint unsigned start_ns;
    initial begin
        repeat (4) @(negedge aclk);
        aresetn = 1;
        read('h00, word); check(word === 1, "version");
        check_capture("before any frame");

        start_ns = cycles * 10;
        read64('h08, first); read64('h08, second);
        check(first >= start_ns && second > first && second <= cycles * 10, "time advances");

        send_frame(8, 0);          check_capture("one frame");
        send_frame(1, 0);          check_capture("single-beat frame");
        send_frame(16, 0); send_frame(16, 0); send_frame(1, 0); send_frame(1, 0);
        check_capture("back-to-back frames");
        random_stall = 1;
        repeat (20) begin send_frame($urandom_range(1, 20), 1); check_capture("backpressure"); end

        // A frame stalled before its first beat is stamped when it is accepted.
        random_stall = 0;
        @(negedge aclk); force m_tready = 0;
        fork
            send_frame(4, 0);
            begin repeat (50) @(negedge aclk); release m_tready; end
        join
        check_capture("stalled first beat");

        // Writes complete and change nothing.
        @(negedge aclk); awaddr = 'h10; wdata = 32'hdeadbeef; awvalid = 1; wvalid = 1; bready = 1;
        do @(posedge aclk); while (!awready);
        @(negedge aclk); awvalid = 0; wvalid = 0;
        check(bvalid === 1'b1 && bresp === 2'b00, "write response");
        @(negedge aclk); bready = 0;
        check_capture("after a write");
        read('h04, word); check(word === 0, "unused offset");
        read('h20, word); check(word === 0, "offset above the registers does not alias");

        // The high word stays paired with the low word across a 32-bit carry.
        @(negedge aclk); force dut.now_ns = 64'h0000_0001_ffff_fff0;
        @(negedge aclk); release dut.now_ns;
        read('h08, word); repeat (8) @(negedge aclk);
        read('h0c, first[31:0]);
        check(word >= 32'hffff_fff0 && first[31:0] === 32'd1, "latched high word");

        // Reset clears the latch and restarts the frame tracking.
        @(negedge aclk); s_tvalid = 1; s_tlast = 0;
        @(negedge aclk); s_tvalid = 0; aresetn = 0;
        repeat (3) @(negedge aclk); aresetn = 1;
        check_capture("after reset");
        send_frame(3, 0);          check_capture("first frame after reset in mid-frame");

        $display("checks=%0d beats=%0d errors=%0d", checks, beats_out, errors);
        if (errors == 0) $display("TEST PASSED");
        else $display("TEST FAILED");
        $finish;
    end

    initial begin #1ms; $display("TEST FAILED: timeout"); $finish; end
endmodule
