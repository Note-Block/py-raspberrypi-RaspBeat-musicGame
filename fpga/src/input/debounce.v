// debounce: 要求输入在 N 个 tick（100us）内保持稳定才更新输出。
// 默认 N=50 -> 5ms。消抖不应达到几十 ms，否则侵蚀判定精度。
`timescale 1ns / 1ps
module debounce #(
    parameter int N = 50   // 5ms @ 100us tick
)(
    input  wire clk,
    input  wire rst,
    input  wire tick_pulse,
    input  wire in,
    output reg  out
);
    localparam int CNT_W = $clog2(N);
    reg [CNT_W-1:0] cnt;

    always @(posedge clk) begin
        if (rst) begin
            out <= 1'b0;
            cnt <= 0;
        end else begin
            if (in != out) begin
                if (tick_pulse) begin
                    if (cnt >= N - 1) begin
                        out <= in;
                        cnt <= 0;
                    end else begin
                        cnt <= cnt + 1'b1;
                    end
                end
            end else begin
                cnt <= 0;
            end
        end
    end
endmodule
