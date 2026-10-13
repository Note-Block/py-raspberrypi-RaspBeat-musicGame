// clock_gen: Basys3 100MHz 输入时钟整形。
// 当前直接透传 100MHz；若需要更高/更低时钟，使用 MMCM/PLL 替换此模块输出，
// 不要在普通逻辑里用组合逻辑制造时钟。
`timescale 1ns / 1ps
module clock_gen #(
    parameter int CLKIN_FREQ_HZ = 100_000_000
)(
    input  wire clk100,
    input  wire rst,
    output wire clk
);
    assign clk = clk100;
endmodule
