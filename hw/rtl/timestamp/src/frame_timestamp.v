// Free-running 64-bit time counter with a per-frame capture latch.
//
// The AXI4-Stream passes through combinationally. The counter value of the
// cycle that accepts the first beat of a frame is latched. A frame ends with
// an accepted beat that has TLAST.
`timescale 1ns / 1ps

module frame_timestamp #(
    parameter integer DATA_WIDTH = 64,
    parameter integer NS_PER_CYCLE = 10
) (
    input  wire                    aclk,
    input  wire                    aresetn,

    input  wire [DATA_WIDTH-1:0]   s_axis_tdata,
    input  wire [DATA_WIDTH/8-1:0] s_axis_tkeep,
    input  wire                    s_axis_tlast,
    input  wire                    s_axis_tvalid,
    output wire                    s_axis_tready,
    output wire [DATA_WIDTH-1:0]   m_axis_tdata,
    output wire [DATA_WIDTH/8-1:0] m_axis_tkeep,
    output wire                    m_axis_tlast,
    output wire                    m_axis_tvalid,
    input  wire                    m_axis_tready,

    input  wire [11:0]             s_axi_awaddr,
    input  wire                    s_axi_awvalid,
    output wire                    s_axi_awready,
    input  wire [31:0]             s_axi_wdata,
    input  wire [3:0]              s_axi_wstrb,
    input  wire                    s_axi_wvalid,
    output wire                    s_axi_wready,
    output wire [1:0]              s_axi_bresp,
    output reg                     s_axi_bvalid,
    input  wire                    s_axi_bready,
    input  wire [11:0]             s_axi_araddr,
    input  wire                    s_axi_arvalid,
    output wire                    s_axi_arready,
    output reg  [31:0]             s_axi_rdata,
    output wire [1:0]              s_axi_rresp,
    output reg                     s_axi_rvalid,
    input  wire                    s_axi_rready
);
    localparam [31:0] VERSION = 32'd1;

    assign m_axis_tdata  = s_axis_tdata;
    assign m_axis_tkeep  = s_axis_tkeep;
    assign m_axis_tlast  = s_axis_tlast;
    assign m_axis_tvalid = s_axis_tvalid;
    assign s_axis_tready = m_axis_tready;

    wire beat = s_axis_tvalid && m_axis_tready;

    reg [63:0] now_ns;
    reg [63:0] capture_ns;
    reg [31:0] frame_count;
    reg        in_frame;

    always @(posedge aclk) begin
        if (!aresetn) begin
            now_ns      <= 64'd0;
            capture_ns  <= 64'd0;
            frame_count <= 32'd0;
            in_frame    <= 1'b0;
        end else begin
            now_ns <= now_ns + NS_PER_CYCLE;
            if (beat) begin
                if (!in_frame) begin
                    capture_ns  <= now_ns;
                    frame_count <= frame_count + 32'd1;
                end
                in_frame <= !s_axis_tlast;
            end
        end
    end

    // Writes have no effect; they are answered so that the bus never hangs.
    wire write = s_axi_awvalid && s_axi_wvalid && !s_axi_bvalid;
    assign s_axi_awready = write;
    assign s_axi_wready  = write;
    assign s_axi_bresp   = 2'b00;

    always @(posedge aclk) begin
        if (!aresetn)          s_axi_bvalid <= 1'b0;
        else if (write)        s_axi_bvalid <= 1'b1;
        else if (s_axi_bready) s_axi_bvalid <= 1'b0;
    end

    // Reading a low word also stores its high word, so that the pair is one value.
    reg [31:0] time_hi;
    reg [31:0] capture_hi;
    wire read = s_axi_arvalid && s_axi_arready;
    assign s_axi_arready = !s_axi_rvalid;
    assign s_axi_rresp   = 2'b00;

    always @(posedge aclk) begin
        if (!aresetn) begin
            s_axi_rvalid <= 1'b0;
            s_axi_rdata  <= 32'd0;
            time_hi      <= 32'd0;
            capture_hi   <= 32'd0;
        end else if (read) begin
            s_axi_rvalid <= 1'b1;
            case (s_axi_araddr[11:2])
                10'd0: s_axi_rdata <= VERSION;
                10'd2: begin s_axi_rdata <= now_ns[31:0];     time_hi    <= now_ns[63:32];     end
                10'd3: s_axi_rdata <= time_hi;
                10'd4: begin s_axi_rdata <= capture_ns[31:0]; capture_hi <= capture_ns[63:32]; end
                10'd5: s_axi_rdata <= capture_hi;
                10'd6: s_axi_rdata <= frame_count;
                default: s_axi_rdata <= 32'd0;
            endcase
        end else if (s_axi_rready) begin
            s_axi_rvalid <= 1'b0;
        end
    end
endmodule
