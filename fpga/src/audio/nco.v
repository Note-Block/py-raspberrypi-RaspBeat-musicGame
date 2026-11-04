// nco: 32bit 相位累加器，输出 50% 占空比方波（最高位）。
`timescale 1ns / 1ps
module nco #(
    parameter PHASE_W = 32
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
    // 未使能时输出低电平（安全状态）：避免停止/暂停后引脚停在直流高电平。
    // 恢复使能时相位从当前值继续（相位连续），不会产生不可预测的重启点。
    assign square = enable ? phase[PHASE_W-1] : 1'b0;
endmodule
