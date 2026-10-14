// tx_fifo: 8-bit 同步 FIFO（SPI 发字节缓冲）。first-word fall-through：dout 组合读队首。
`timescale 1ns / 1ps
module tx_fifo #(
    parameter DEPTH = 256,
    parameter ADDR_W = $clog2(DEPTH)
)(
    input  wire        clk,
    input  wire        rst,
    input  wire        push,
    input  wire [7:0]  din,
    input  wire        pop,
    output wire [7:0]  dout,
    output wire        empty,
    output wire        full
);
    reg [7:0] mem [0:DEPTH-1];
    reg [ADDR_W:0] wr_ptr, rd_ptr;

    wire w_full  = (wr_ptr[ADDR_W-1:0] == rd_ptr[ADDR_W-1:0]) && (wr_ptr[ADDR_W] != rd_ptr[ADDR_W]);
    wire w_empty = (wr_ptr == rd_ptr);
    assign full  = w_full;
    assign empty = w_empty;

    // first-word fall-through：dout 始终是队首
    assign dout = mem[rd_ptr[ADDR_W-1:0]];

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
endmodule
