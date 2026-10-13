// rx_fifo: 8-bit 同步 FIFO（SPI 收字节缓冲）。
`timescale 1ns / 1ps
module rx_fifo #(
    parameter int DEPTH = 256
)(
    input  wire        clk,
    input  wire        rst,
    input  wire        push,
    input  wire [7:0]  din,
    input  wire        pop,
    output reg  [7:0]  dout,
    output wire        empty,
    output wire        full
);
    localparam int ADDR_W = $clog2(DEPTH);
    reg [7:0] mem [DEPTH];
    reg [ADDR_W:0] wr_ptr, rd_ptr;

    wire w_full  = (wr_ptr[ADDR_W-1:0] == rd_ptr[ADDR_W-1:0]) && (wr_ptr[ADDR_W] != rd_ptr[ADDR_W]);
    wire w_empty = (wr_ptr == rd_ptr);
    assign full  = w_full;
    assign empty = w_empty;

    always @(posedge clk) begin
        if (rst) begin
            wr_ptr <= 0; rd_ptr <= 0;
        end else begin
            if (push && !w_full) begin
                mem[wr_ptr[ADDR_W-1:0]] <= din;
                wr_ptr <= wr_ptr + 1'b1;
            end
            if (pop && !w_empty) begin
                rd_ptr <= rd_ptr + 1'b1;
            end
        end
    end
    always @(posedge clk) begin
        if (pop && !w_empty) dout <= mem[rd_ptr[ADDR_W-1:0]];
    end
endmodule
