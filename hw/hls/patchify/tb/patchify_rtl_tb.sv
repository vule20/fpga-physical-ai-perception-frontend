`timescale 1ns / 1ps

module patchify_rtl_tb;
    localparam int FrameBeats = 512 * 512 * 3 / 8;
    localparam int TotalBeats = 2 * FrameBeats;

    logic clock = 0;
    always #1.667 clock = ~clock;

    logic reset_n = 0;
    logic write_address_valid = 0;
    logic write_data_valid = 0;
    wire write_address_ready, write_data_ready, write_response, input_ready;
    logic input_valid = 0;
    logic input_last = 0;
    logic [63:0] input_data;
    wire [63:0] output_data;
    wire [7:0] output_keep, output_strb;
    wire output_valid, output_last;
    logic output_ready = 0;

    int sent = 0;
    int received = 0;
    int cycles = 0;
    int input_gaps = 0;
    int output_stalls = 0;
    int input_file, expected_file;
    string input_path, expected_path;

    patchify_top dut (
        .ap_clk(clock), .ap_rst_n(reset_n),
        .input_r_TDATA(input_data), .input_r_TVALID(input_valid),
        .input_r_TREADY(input_ready), .input_r_TKEEP(8'hff),
        .input_r_TSTRB(8'hff), .input_r_TLAST(input_last),
        .output_r_TDATA(output_data), .output_r_TVALID(output_valid),
        .output_r_TREADY(output_ready), .output_r_TKEEP(output_keep),
        .output_r_TSTRB(output_strb), .output_r_TLAST(output_last),
        .s_axi_control_AWVALID(write_address_valid),
        .s_axi_control_AWREADY(write_address_ready), .s_axi_control_AWADDR(4'h0),
        .s_axi_control_WVALID(write_data_valid), .s_axi_control_WREADY(write_data_ready),
        .s_axi_control_WDATA(32'h81), .s_axi_control_WSTRB(4'hf),
        .s_axi_control_BVALID(write_response), .s_axi_control_BREADY(1'b1),
        .s_axi_control_ARVALID(1'b0), .s_axi_control_ARADDR(4'h0),
        .s_axi_control_RREADY(1'b1)
    );

    function automatic logic [63:0] read_beat(input int stream);
        logic [63:0] file_order;
        if ($fread(file_order, stream) != 8)
            $fatal(1, "Truncated RGB fixture");
        for (int lane = 0; lane < 8; ++lane)
            read_beat[8*lane +: 8] = file_order[8*(7-lane) +: 8];
    endfunction

    initial begin
        if (!$value$plusargs("input=%s", input_path) ||
            !$value$plusargs("expected=%s", expected_path))
            $fatal(1, "Pass +input=<input.rgb> and +expected=<expected.rgb>");
        input_file = $fopen(input_path, "rb");
        expected_file = $fopen(expected_path, "rb");
        if (!input_file || !expected_file)
            $fatal(1, "Could not open RGB fixtures");

        repeat (4) @(negedge clock);
        reset_n = 1;

        // Enable auto-restart and queue both frames on the same input stream.
        write_address_valid = 1;
        do @(posedge clock); while (!write_address_ready);
        @(negedge clock);
        write_address_valid = 0;
        write_data_valid = 1;
        do @(posedge clock); while (!write_data_ready);
        @(negedge clock);
        write_data_valid = 0;
        do @(posedge clock); while (!write_response);

        for (int beat = 0; beat < TotalBeats; ++beat) begin
            @(negedge clock);
            if (beat % 43 == 0) begin
                input_valid = 0;
                repeat (5) @(negedge clock);
            end
            input_data = read_beat(input_file);
            input_last = beat % FrameBeats == FrameBeats - 1;
            input_valid = 1;
            do @(posedge clock); while (!input_ready);
            ++sent;
        end
        @(negedge clock);
        input_valid = 0;
        wait (received == TotalBeats);
        repeat (16) @(negedge clock);
        if (input_gaps == 0 || output_stalls == 0)
            $fatal(1, "Did not exercise both interfaces");
        $display("Compared 2 RTL frames exactly (%0d input gaps, %0d output stalls)",
                 input_gaps, output_stalls);
        $finish;
    end

    always @(negedge clock) begin
        // Pause the receiver for seven cycles out of every 31.
        output_ready <= cycles % 31 >= 7;
    end

    logic held = 0;
    logic [80:0] held_payload;
    always @(posedge clock) begin
        if (reset_n) begin
            ++cycles;
            if (cycles > 1_000_000)
                $fatal(1, "Timed out after %0d input and %0d output beats", sent, received);
            if (input_ready && !input_valid)
                ++input_gaps;
            if (held && (output_valid !== 1'b1 ||
                {output_data, output_keep, output_strb, output_last} !== held_payload))
                $fatal(1, "Output changed while stalled at beat %0d", received);
            held = output_valid && !output_ready;
            held_payload = {output_data, output_keep, output_strb, output_last};
            if (held)
                ++output_stalls;
            if (output_valid && output_ready) begin
                if (received >= TotalBeats)
                    $fatal(1, "Unexpected extra output");
                if (output_keep !== 8'hff || output_strb !== 8'hff ||
                    output_last !== (received % FrameBeats == FrameBeats - 1) ||
                    output_data !== read_beat(expected_file))
                    $fatal(1, "Data or framing mismatch at output beat %0d", received);
                ++received;
            end
        end
    end
endmodule
