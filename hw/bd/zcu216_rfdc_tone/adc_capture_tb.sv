`timescale 1ns/1ps

module adc_capture_tb;
    logic clk = 0;
    always #2 clk = ~clk;
    logic reset_n = 0, arm = 0, valid = 0;
    logic [127:0] stream_data = 0;
    wire done, ready, ram_en;
    wire [15:0] strobes;
    wire [31:0] addr;
    wire [127:0] ram_data;
    adc_capture dut (
        .aclk(clk), .aresetn(reset_n), .arm(arm), .done(done),
        .s_axis_tdata(stream_data), .s_axis_tvalid(valid), .s_axis_tready(ready),
        .ram_addr(addr), .ram_en(ram_en), .ram_we(strobes), .ram_data(ram_data)
    );

    logic [127:0] memory [0:255];
    int writes = 0;
    always @(posedge clk) begin
        if (ram_en) begin
            if (!ready || !valid || strobes != '1 || addr[3:0] != 0 || addr >= 4096)
                $fatal(1, "Invalid RAM write");
            memory[addr >> 4] <= ram_data;
            writes = writes + 1;
        end
    end

    task automatic snapshot(input int start);
        valid = 1;
        for (int word = 0; word < 256; word++) begin
            stream_data = 128'(start + word);
            @(negedge clk);
            if (done != (word == 255)) $fatal(1, "Incorrect capture length");
        end
        for (int word = 0; word < 256; word++)
            if (memory[word] !== 128'(start + word))
                $fatal(1, "Wrong capture data at word %0d", word);
    endtask

    initial begin
        repeat (2) @(negedge clk);
        if (ready || ram_en || done) $fatal(1, "Unexpected reset state");
        reset_n = 1;
        valid = 1;
        repeat (3) @(negedge clk);
        if (!ready || writes != 0) $fatal(1, "Disarmed capture wrote memory");
        valid = 0;
        arm = 1;
        repeat (3) @(negedge clk);

        // A gap discards the partial capture and resets the write address.
        valid = 1;
        repeat (4) @(negedge clk);
        valid = 0;
        @(negedge clk);
        snapshot(4096);
        repeat (4) @(negedge clk);
        if (writes != 260 || !done) $fatal(1, "Capture did not stop at the end");

        valid = 0;
        arm = 0;
        repeat (4) @(negedge clk);
        if (done) $fatal(1, "Capture could not rearm");
        arm = 1;
        repeat (3) @(negedge clk);
        snapshot(8192);
        $display("PASS: two 2,048-sample captures, gap recovery and rearm");
        $finish;
    end

    initial begin
        #10000;
        $fatal(1, "Timed out");
    end
endmodule
