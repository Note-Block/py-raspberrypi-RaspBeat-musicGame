// system_timer: 从上电/复位起持续运行的 System Time（单位 100us tick）。
// 同时输出每 100us 一个周期的 tick_pulse，供 game_timer/debounce 使用。
`timescale 1ns / 1ps
module system_timer #(
    parameter int CLK_FREQ_HZ = 100_000_000,   // 100MHz
    parameter int TICK_US     = 100             // 1 game tick = 100us
)(
    input  wire        clk,
    input  wire        rst,
    output reg  [31:0] system_tick,
    output reg         tick_pulse
);
    localparam int CYCLES_PER_TICK = CLK_FREQ_HZ * TICK_US / 1_000_000;  // 10000
    localparam int CNT_W = $clog2(CYCLES_PER_TICK);

    reg [CNT_W-1:0] cnt;

    always @(posedge clk) begin
        if (rst) begin
            system_tick <= 0;
            cnt         <= 0;
            tick_pulse  <= 1'b0;
        end else begin
            tick_pulse <= 1'b0;
            if (cnt >= CYCLES_PER_TICK - 1) begin
                cnt        <= 0;
                tick_pulse <= 1'b1;
                system_tick <= system_tick + 1'b1;
            end else begin
                cnt <= cnt + 1'b1;
            end
        end
    end
endmodule
