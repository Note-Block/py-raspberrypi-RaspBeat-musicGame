// edge_detector: 从消抖后的稳定电平产生 DOWN(0->1) / UP(1->0) 单周期脉冲。
`timescale 1ns / 1ps
module edge_detector(
    input  wire clk,
    input  wire rst,
    input  wire in,
    output reg  down,
    output reg  up
);
    reg prev;

    always @(posedge clk) begin
        if (rst) begin
            prev <= 1'b0;
            down <= 1'b0;
            up   <= 1'b0;
        end else begin
            prev <= in;
            down <= in && !prev;
            up   <= !in && prev;
        end
    end
endmodule
