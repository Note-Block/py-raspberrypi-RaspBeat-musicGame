`timescale 1ns / 1ps
// tb_nco: 【论文图 3.11 发声单元输出波形】的波形源
//
// 展示三件事（正好对应 3.3.7 节的文字）：
//   1. enable=1 时相位累加器持续累加，最高位输出 50% 占空比方波；
//   2. enable=0 时输出立即拉低，但相位保持（不清零）；
//   3. 再次 enable 时相位从保持值继续——相位连续，不会产生跳变。
//
// 建议加入波形的信号（Scope: tb_nco -> u）：
//   clk / rst / enable / phase_inc
//   u.phase[31:0]   相位累加器（enable=0 时平台明显）
//   u.phase[31]     方波来源位
//   square          NCO 输出（A4 = 440 Hz，周期 2.272 ms）
module tb_nco;

    reg         clk = 1'b0;
    reg         rst = 1'b1;
    reg         enable = 1'b0;
    reg  [31:0] phase_inc = 32'd18898;      // 18898 * 100MHz / 2^32 = 440.0 Hz
    wire        square;

    nco u(.clk(clk), .rst(rst), .phase_inc(phase_inc),
          .enable(enable), .square(square));

    always #5 clk = ~clk;                   // 100 MHz

    integer    errors = 0;
    reg        prev_sq = 1'b0;
    integer    cycles = 0;
    time       t_rise = 0, t_prev_rise = 0, period = 0;
    reg        measuring = 1'b0;
    integer    high_clk = 0, total_clk = 0;
    reg [31:0] phase_hold = 0;

    always @(posedge clk) begin
        if (square && !prev_sq) begin       // 上升沿
            t_prev_rise = t_rise;
            t_rise      = $time;
            cycles      = cycles + 1;
            if (cycles >= 2) period = t_rise - t_prev_rise;
            if (cycles == 1) begin          // 从第 1 个上升沿开始统计占空比
                high_clk = 0;
                total_clk = 0;
                measuring = 1'b1;
            end
            if (cycles == 3) measuring = 1'b0;   // 到第 3 个上升沿为止 = 2 个完整周期
        end
        prev_sq = square;

        if (measuring) begin
            total_clk = total_clk + 1;
            if (square) high_clk = high_clk + 1;
        end
    end

    initial begin
        $display("");
        $display("==============================================================");
        $display("  发声单元（NCO）：方波 / 占空比 / 相位连续性  (tb_nco)");
        $display("  phase_inc=%0d -> 目标 440 Hz（周期 2.272 ms）", phase_inc);
        $display("==============================================================");

        #100 rst = 1'b0;

        // ---- 1) 未使能：输出必须为 0 ----
        #1000000;                           // 1ms
        if (square !== 1'b0) begin
            errors = errors + 1;
            $display("  FAIL: enable=0 时 square 不为 0");
        end else begin
            $display("  [1] enable=0 : square 恒为 0（安全状态，无直流输出）");
        end

        // ---- 2) 使能：起振，测周期与占空比 ----
        enable = 1'b1;
        #7000000;                           // 7ms，保证至少 3 个上升沿（2 个完整周期）
        measuring = 1'b0;
        if (cycles < 2) begin
            errors = errors + 1;
            $display("  FAIL: 5ms 内只出现 %0d 个上升沿", cycles);
        end else if ((period < 2260000) || (period > 2290000)) begin
            errors = errors + 1;
            $display("  FAIL: 周期 = %0d ns（应约 2.272 ms）", period);
        end else begin
            $display("  [2] enable=1 : 实测周期 = %0d.%03d ms（%0d.%0d Hz），周期数 %0d",
                     period / 1000000, (period % 1000000) / 1000,
                     1000000000 / period, (1000000000 % period) / 100000000,
                     cycles);
        end
        if (total_clk > 0) begin
            $display("      占空比 = %0d.%0d %%（半个周期 %0d 个时钟）",
                     (high_clk * 1000 / total_clk) / 10,
                     (high_clk * 1000 / total_clk) % 10,
                     high_clk / 2);
            // 半周期不是整数个时钟，允许 ±0.5%
            if ((high_clk * 1000 / total_clk) < 495 || (high_clk * 1000 / total_clk) > 505) begin
                errors = errors + 1;
                $display("  FAIL: 占空比偏离 50%% 超过 0.5%%");
            end
        end

        // ---- 3) 关闭：输出拉低，相位保持 ----
        phase_hold = u.phase;
        enable = 1'b0;
        #1000000;                           // 1ms
        if (square !== 1'b0) begin
            errors = errors + 1;
            $display("  FAIL: enable 拉低后 square 仍为 1");
        end else if (u.phase !== phase_hold) begin
            errors = errors + 1;
            $display("  FAIL: enable=0 期间相位仍在变化（%0h -> %0h）", phase_hold, u.phase);
        end else begin
            $display("  [3] enable=0 : square 立即拉低，相位保持 0x%08h（未清零）", phase_hold);
        end

        // ---- 4) 再次使能：相位连续 ----
        enable = 1'b1;
        #100000;                            // 100us，应有 10000 个时钟的累加
        if (u.phase <= phase_hold) begin
            errors = errors + 1;
            $display("  FAIL: 恢复使能后相位没有继续累加");
        end else begin
            $display("  [4] enable=1 : 相位从 0x%08h 继续到 0x%08h（相位连续，无跳变）",
                     phase_hold, u.phase);
        end

        $display("==============================================================");
        if (errors == 0) $display("  PASS");
        else             $display("  FAILED: %0d error(s)", errors);
        $display("==============================================================");
        $finish;
    end

endmodule
