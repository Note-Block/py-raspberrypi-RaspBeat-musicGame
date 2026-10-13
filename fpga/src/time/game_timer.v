// game_timer: 游戏时间（单位 100us tick）。
// start -> 清零并运行；pause -> 停止推进；resume -> 继续；stop -> 清零并停止。
// Game Time 不由 SPI 时钟驱动，只由 tick_pulse 推进。
`timescale 1ns / 1ps
module game_timer(
    input  wire        clk,
    input  wire        rst,
    input  wire        tick_pulse,   // 每 100us 一个脉冲
    input  wire        start,
    input  wire        pause,
    input  wire        resume,
    input  wire        stop,
    output reg  [31:0] game_tick,
    output wire        running
);
    reg running_r;

    assign running = running_r;

    always @(posedge clk) begin
        if (rst) begin
            game_tick <= 0;
            running_r <= 1'b0;
        end else begin
            if (start) begin
                game_tick <= 0;
                running_r <= 1'b1;
            end else if (stop) begin
                game_tick <= 0;
                running_r <= 1'b0;
            end else if (pause) begin
                running_r <= 1'b0;
            end else if (resume) begin
                running_r <= 1'b1;
            end else if (tick_pulse && running_r) begin
                game_tick <= game_tick + 1'b1;
            end
        end
    end
endmodule
