// nco: 32bit 相位累加器，输出 50% 占空比方波（最高位）。
`timescale 1ns / 1ps
module nco #(
    parameter int PHASE_W = 32
)(
    input  wire                 clk,
    input  wire                 rst,
    input  wire [PHASE_W-1:0]   phase_inc,
    input  wire                 enable,
    output wire                 square
);
    reg [PHASE_W-1:0] phase;
    always @(posedge clk) begin
        if (rst) phase <= 0;
        else if (enable) phase <= phase + phase_inc;
    end
    assign square = phase[PHASE_W-1];
endmodule
