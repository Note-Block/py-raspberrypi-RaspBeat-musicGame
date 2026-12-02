// tb_game_timer: 【论文图 3.8 计时器暂停与恢复时序】的波形源
//
// 用真实的 100us tick（与 system_timer 完全一致：1 个时钟周期宽），
// 因此波形上的时间轴就是真实时间，可以直接量出"每格 100us"。
//
// 流程：START（清零并运行）-> 跑 1ms -> PAUSE（冻结）-> 暂停 2ms
//       -> RESUME（从冻结点继续）-> 再跑 1ms -> STOP（清零并停止）
//
// 建议加入波形的信号（Scope: tb_game_timer）：
//   clk / rst
//   tick_pulse        每 100us 一个脉冲
//   start / pause / resume / stop   四条控制脉冲
//   game_tick         0 -> 10 -> 20（冻结 2ms 仍为 20）-> 30 -> 0
//   running           start/resume 为 1，pause/stop 为 0
`timescale 1ns / 1ps
module tb_game_timer;

    reg  clk = 1'b0;
    reg  rst = 1'b1;
    reg  start = 1'b0, pause = 1'b0, resume = 1'b0, stop = 1'b0;
    wire [31:0] game_tick;
    wire        running;

    // ---- 真实 tick 源：每 100us 出一个 1 周期宽的脉冲（与 system_timer 一致）----
    reg [13:0] div = 14'd0;                 // 0..9999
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

    game_timer u(.clk(clk), .rst(rst), .tick_pulse(tick_pulse),
                 .start(start), .pause(pause), .resume(resume), .stop(stop),
                 .game_tick(game_tick), .running(running));

    always #5 clk = ~clk;                   // 100 MHz

    integer    errors = 0;
    reg [31:0] t_start, t_pause, t_resume;

    initial begin
        $display("");
        $display("==============================================================");
        $display("  游戏计时器：START / PAUSE / RESUME / STOP  (tb_game_timer)");
        $display("  时间基准：1 tick = 100 us");
        $display("==============================================================");

        #100 rst = 1'b0;
        #200000;                            // 200us，等 tick 源稳定

        // ---- 1) START ----
        start = 1'b1; #20 start = 1'b0;
        if ((game_tick !== 32'd0) || (running !== 1'b1)) begin
            errors = errors + 1;
            $display("  FAIL: START 未清零或未运行 (tick=%0d running=%b)", game_tick, running);
        end else begin
            $display("  START  : game_tick 清零并开始递增，running=1");
        end

        #1000000;                           // 1 ms = 10 tick
        t_start = game_tick;
        if ((t_start < 32'd9) || (t_start > 32'd12)) begin
            errors = errors + 1;
            $display("  FAIL: 运行 1ms 后 game_tick=%0d（应约 10）", t_start);
        end else begin
            $display("  跑 1ms : game_tick = %0d（约 10 个 tick）", t_start);
        end

        // ---- 2) PAUSE ----
        pause = 1'b1; #20 pause = 1'b0;
        if (running !== 1'b0) begin
            errors = errors + 1;
            $display("  FAIL: PAUSE 后 running 仍为 1");
        end
        t_pause = game_tick;
        $display("  PAUSE  : 冻结于 game_tick = %0d", t_pause);

        #2000000;                           // 暂停 2ms（期间应有 20 个 tick）
        if (game_tick !== t_pause) begin
            errors = errors + 1;
            $display("  FAIL: 暂停 2ms 后 game_tick 从 %0d 变成 %0d（应冻结）",
                     t_pause, game_tick);
        end else begin
            $display("  停 2ms : game_tick 仍为 %0d（已冻结，未丢时间）", game_tick);
        end

        // ---- 3) RESUME ----
        resume = 1'b1; #20 resume = 1'b0;
        if (running !== 1'b1) begin
            errors = errors + 1;
            $display("  FAIL: RESUME 后 running 仍为 0");
        end
        #1000000;                           // 再跑 1ms
        t_resume = game_tick;
        if (t_resume <= t_pause) begin
            errors = errors + 1;
            $display("  FAIL: RESUME 后 game_tick 没有继续递增（仍为 %0d）", game_tick);
        end else begin
            $display("  RESUME : 从 %0d 继续，再跑 1ms -> game_tick = %0d",
                     t_pause, t_resume);
        end

        // ---- 4) STOP ----
        stop = 1'b1; #20 stop = 1'b0;
        if ((game_tick !== 32'd0) || (running !== 1'b0)) begin
            errors = errors + 1;
            $display("  FAIL: STOP 未清零 (tick=%0d running=%b)", game_tick, running);
        end else begin
            $display("  STOP   : game_tick 清零，running=0");
        end

        #500000;                            // 停 0.5ms，确认不再变化
        if (game_tick !== 32'd0) begin
            errors = errors + 1;
            $display("  FAIL: STOP 之后 game_tick 又在递增（%0d）", game_tick);
        end

        $display("==============================================================");
        if (errors == 0) $display("  PASS");
        else             $display("  FAILED: %0d error(s)", errors);
        $display("==============================================================");
        $finish;
    end

endmodule
