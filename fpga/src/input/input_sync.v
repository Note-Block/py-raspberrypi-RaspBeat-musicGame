// input_sync: 对外部异步输入做两级同步。
`timescale 1ns / 1ps
module input_sync(
    input  wire clk,
    input  wire d,
    output wire q
);
    reg q1, q2;
    always @(posedge clk) begin
        q1 <= d;
        q2 <= q1;
    end
    assign q = q2;
endmodule
