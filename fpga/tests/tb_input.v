// tb_input: 【论文图 3.9 按键消抖仿真】的波形源
//
// 三个用例，正好构成图 3.9 需要的三段波形：
//   ① 2ms 的短脉冲（模拟干扰/触点抖动）—— 计数到 19 就回落，输出不变；
//   ② 真实按下（1.2ms 抖动 + 稳定保持）—— 计数到 49 才把输出拉高，延迟 ≈ 5ms；
//   ③ 释放（抖动 + 稳定保持）—— 同样 5ms 后输出回落，产生 UP 脉冲。
//
// 时间基准是真实的：tick_pulse 每 100us 一个、宽度 1 个时钟周期
// （与 system_timer 一致），所以波形上量到的就是真实毫秒数。
//
// 建议加入波形的信号（Scope: tb_input）：
//   key          原始按键电平（带抖动）
//   key_sync     两级同步后的电平
//   u_deb.cnt    消抖计数器（0 → 49 才翻转，中途回落的清零过程清晰可见）
//   stable       消抖后的稳定电平
//   down / up    按下/抬起单周期脉冲
//   tick_pulse   每 100us 一个
`timescale 1ns / 1ps
module tb_input;

    reg  clk = 1'b0;
    reg  rst = 1'b1;
    reg  key = 1'b0;
    wire key_sync;
    wire stable, down, up;

    // ---- 真实 tick 源：每 100us 一个 1 周期宽的脉冲 ----
    reg [13:0] div = 14'd0;
    reg        tick_pulse = 1'b0;
    always @(posedge clk) begin
        if (div == 14'd9999) begin
            div        <= 14'd0;
            tick_pulse <= 1'b1;
        end else begin
            div        <= div + 1'b1;
            tick_pulse <= 1'b0;
        end
    end

    input_sync u_sync(.clk(clk), .d(key), .q(key_sync));
    debounce #(.N(50)) u_deb(.clk(clk), .rst(rst), .tick_pulse(tick_pulse),
                             .in(key_sync), .out(stable));
    edge_detector u_edge(.clk(clk), .rst(rst), .in(stable), .down(down), .up(up));

    always #5 clk = ~clk;                   // 100 MHz

    integer    down_count = 0, up_count = 0;
    integer    errors = 0;
    time       t_key_rise = 0, t_key_fall = 0;
    time       t_stable_rise = 0, t_stable_fall = 0;
    time       delay_press = 0, delay_release = 0;

    always @(posedge key)  t_key_rise = $time;      // 抖动中最后一次上升沿
    always @(negedge key)  t_key_fall = $time;      // 抖动中最后一次下降沿
    always @(posedge stable) begin
        if (!rst) begin                             // 复位期间 X->0 的跳变不算
            t_stable_rise = $time;
            down_count = down_count + 1;
        end
    end
    always @(negedge stable) begin
        if (!rst) begin
            t_stable_fall = $time;
            up_count = up_count + 1;
        end
    end

    initial begin
        $display("");
        $display("==============================================================");
        $display("  按键消抖：短脉冲抑制 / 5ms 稳定计数  (tb_input)");
        $display("  消抖阈值 N=50 -> 50 x 100us = 5 ms");
        $display("==============================================================");

        #100 rst = 1'b0;
        #200000;                            // 200us

        // ---------------- 用例 1：2ms 短脉冲（应被抑制） ----------------
        $display("  [用例 1] 2ms 短脉冲");
        key = 1'b1;
        #2000000;                           // 2ms = 20 tick，不够 50
        key = 1'b0;
        #1000000;                           // 回落保持 1ms，计数器清零
        if (stable !== 1'b0) begin
            errors = errors + 1;
            $display("    FAIL: 2ms 短脉冲把输出拉高了（消抖失效）");
        end else if (down_count !== 0) begin
            errors = errors + 1;
            $display("    FAIL: 短脉冲产生了 DOWN 脉冲");
        end else begin
            $display("    OK  : 计数最多 19 即回落，输出保持 0，无 DOWN 脉冲");
        end

        // ---------------- 用例 2：真实按下（抖动 1.2ms + 稳定） ----------------
        $display("  [用例 2] 按下（1.2ms 抖动，随后稳定）");
        key = 1'b1; #300000 key = 1'b0;
        #300000 key = 1'b1; #300000 key = 1'b0;
        #300000 key = 1'b1;                    // 此后稳定为 1
        #8000000;                           // 给够 5ms 消抖 + 余量
        if (stable !== 1'b1) begin
            errors = errors + 1;
            $display("    FAIL: 稳定按下 8ms 后输出仍为 0");
        end else if (down_count !== 1) begin
            errors = errors + 1;
            $display("    FAIL: DOWN 脉冲 %0d 次（应为 1）", down_count);
        end else begin
            delay_press = t_stable_rise - t_key_rise;
            $display("    OK  : DOWN 脉冲 1 次；stable 于 %0d.%03d ms 拉高，消抖延迟 %0d.%03d ms",
                     t_stable_rise / 1000000, (t_stable_rise % 1000000) / 1000,
                     delay_press / 1000000, (delay_press % 1000000) / 1000);
            if ((delay_press < 4700000) || (delay_press > 5400000)) begin
                errors = errors + 1;
                $display("    FAIL: 消抖延迟不在 4.7~5.4ms（实测 %0d ns）", delay_press);
            end
        end

        #2000000;                           // 保持按下 2ms（波形上可见稳定高电平）

        // ---------------- 用例 3：释放（抖动 1.2ms + 稳定） ----------------
        $display("  [用例 3] 松开（1.2ms 抖动，随后稳定）");
        key = 1'b0; #300000 key = 1'b1;
        #300000 key = 1'b0; #300000 key = 1'b1;
        #300000 key = 1'b0;                    // 此后稳定为 0
        #8000000;
        if (stable !== 1'b0) begin
            errors = errors + 1;
            $display("    FAIL: 稳定松开 8ms 后输出仍为 1");
        end else if (up_count !== 1) begin
            errors = errors + 1;
            $display("    FAIL: UP 脉冲 %0d 次（应为 1）", up_count);
        end else begin
            delay_release = t_stable_fall - t_key_fall;
            $display("    OK  : UP 脉冲 1 次；stable 于 %0d.%03d ms 拉低，消抖延迟 %0d.%03d ms",
                     t_stable_fall / 1000000, (t_stable_fall % 1000000) / 1000,
                     delay_release / 1000000, (delay_release % 1000000) / 1000);
            if ((delay_release < 4700000) || (delay_release > 5400000)) begin
                errors = errors + 1;
                $display("    FAIL: 释放延迟不在 4.7~5.4ms（实测 %0d ns）", delay_release);
            end
        end

        $display("==============================================================");
        if (errors == 0) $display("  PASS  (按下/释放各 1 次边沿，短脉冲被抑制)");
        else             $display("  FAILED: %0d error(s)", errors);
        $display("==============================================================");
        $finish;
    end

endmodule
