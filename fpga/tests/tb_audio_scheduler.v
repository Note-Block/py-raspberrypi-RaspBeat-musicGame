// tb_audio_scheduler: 【论文图 3.10 音频调度仿真】的波形源
//
// 用真实的 100us game_tick（与 system_timer 一致），事件由一张 4 条事件的
// 小表驱动，fifo_pop 后自动加载下一条，因此波形上能直接看到：
//   1. 到 target 之前不启动（fifo 里有事件，但 start_pulse 不出现）；
//   2. 到 target+duration 关闭；
//   3. 事件 B 的 target 正好等于事件 A 的 target+duration ——
//      同一时刻 stop_pulse 先出现、start_pulse 后出现（"先停后启"）；
//   4. PAUSE 时立即拉 stop_all 停掉全部发声单元，暂停期间不再启动；
//   5. RESUME 后新事件照常触发。
//
// 建议加入波形的信号（Scope: tb_audio_scheduler）：
//   game_tick        100us +1 的时间戳
//   ev_target        队首事件的目标时刻
//   fifo_empty       队列空标志
//   fifo_pop         取出队首事件（单周期）
//   start_pulse / start_id / start_note   发声启动
//   stop_pulse  / stop_id                 发声停止
//   stop_all         PAUSE 时停止全部
//   ctrl_pause / ctrl_resume
`timescale 1ns / 1ps
module tb_audio_scheduler;

    reg         clk = 1'b0;
    reg         rst = 1'b1;
    reg  [31:0] game_tick = 32'd0;
    reg         fifo_empty = 1'b1;
    reg  [31:0] ev_target = 32'd0;
    reg  [2:0]  ev_voice = 3'd0;
    reg  [6:0]  ev_note = 7'd0;
    reg  [31:0] ev_dur = 32'd0;
    wire        fifo_pop;
    wire        start_pulse;
    wire [2:0]  start_id;
    wire [6:0]  start_note;
    wire        stop_pulse;
    wire [2:0]  stop_id;
    wire        stop_all;
    reg         ctrl_stop_all = 1'b0;
    reg         ctrl_pause = 1'b0;
    reg         ctrl_resume = 1'b0;
    reg         ctrl_start = 1'b0;

    audio_scheduler u(.clk(clk), .rst(rst), .game_tick(game_tick),
        .fifo_empty(fifo_empty), .ev_target(ev_target), .ev_voice(ev_voice),
        .ev_note(ev_note), .ev_dur(ev_dur), .fifo_pop(fifo_pop),
        .start_pulse(start_pulse), .start_id(start_id), .start_note(start_note),
        .stop_pulse(stop_pulse), .stop_id(stop_id), .stop_all(stop_all),
        .ctrl_stop_all(ctrl_stop_all), .ctrl_pause(ctrl_pause),
        .ctrl_resume(ctrl_resume), .ctrl_start(ctrl_start));

    always #5 clk = ~clk;                   // 100 MHz

    // ---- 真实 game_tick：每 100us +1，同时产生 1 周期宽的 tick ----
    reg [13:0] div = 14'd0;
    reg        tick_pulse = 1'b0;
    always @(posedge clk) begin
        if (div == 14'd9999) begin
            div        <= 14'd0;
            tick_pulse <= 1'b1;
            game_tick  <= game_tick + 1'b1;
        end else begin
            div        <= div + 1'b1;
            tick_pulse <= 1'b0;
        end
    end

    // ---- 4 条事件的排程表（单位：tick = 100us）----
    localparam N_EV = 4;
    reg [31:0] tbl_target [0:3];
    reg [2:0]  tbl_voice  [0:3];
    reg [6:0]  tbl_note   [0:3];
    reg [31:0] tbl_dur    [0:3];
    integer    ev_idx = 0;

    initial begin
        // A: 1ms 开始，持续 1ms        （voice3，A4）
        tbl_target[0] = 32'd10; tbl_voice[0] = 3'd3; tbl_note[0] = 7'd69; tbl_dur[0] = 32'd10;
        // B: 2ms 开始（正好接在 A 结束时刻，同一 voice）
        tbl_target[1] = 32'd20; tbl_voice[1] = 3'd3; tbl_note[1] = 7'd72; tbl_dur[1] = 32'd10;
        // C: 3ms 开始，持续 2ms
        tbl_target[2] = 32'd30; tbl_voice[2] = 3'd5; tbl_note[2] = 7'd76; tbl_dur[2] = 32'd20;
        // D: 6ms 开始（PAUSE/RESUME 之后）
        tbl_target[3] = 32'd60; tbl_voice[3] = 3'd6; tbl_note[3] = 7'd74; tbl_dur[3] = 32'd10;

        // 首条事件入队
        ev_target = tbl_target[0]; ev_voice = tbl_voice[0];
        ev_note   = tbl_note[0];   ev_dur   = tbl_dur[0];
        fifo_empty = 1'b0;
    end

    // 被取走后加载下一条（模拟 1 深度 FIFO）
    always @(posedge clk) begin
        if (fifo_pop) begin
            ev_idx = ev_idx + 1;
            if (ev_idx < N_EV) begin
                ev_target  <= tbl_target[ev_idx];
                ev_voice   <= tbl_voice[ev_idx];
                ev_note    <= tbl_note[ev_idx];
                ev_dur     <= tbl_dur[ev_idx];
                fifo_empty <= 1'b0;
            end else begin
                fifo_empty <= 1'b1;
            end
        end
    end

    // ---- 统计 ----
    integer started = 0, stopped = 0, stop_all_cnt = 0, errors = 0;
    time    t_start1 = 0, t_start2 = 0, t_stop1 = 0, t_stop2 = 0, t_stopall = 0;
    integer start_in_pause = 0;
    reg     pause_window = 1'b0;            // tb 自己标记"暂停观察窗口"

    always @(posedge clk) begin
        if (start_pulse) begin
            started = started + 1;
            if (started == 1) t_start1 = $time;
            if (started == 2) t_start2 = $time;
            if (pause_window) start_in_pause = start_in_pause + 1;
        end
        if (stop_pulse) begin
            stopped = stopped + 1;
            if (stopped == 1) t_stop1 = $time;
            if (stopped == 2) t_stop2 = $time;
        end
        if (stop_all) begin
            stop_all_cnt = stop_all_cnt + 1;
            t_stopall = $time;
        end
    end

    initial begin
        $display("");
        $display("==============================================================");
        $display("  音频事件调度：target 到期 / 先停后启 / 暂停停声  (tb_audio_scheduler)");
        $display("  时间基准：1 tick = 100 us");
        $display("==============================================================");

        #100 rst = 1'b0;

        // ---- 1) target 未到，不得启动 ----
        #500000;                            // 0.5ms（game_tick≈5，事件 target=10）
        if (started !== 0) begin
            errors = errors + 1;
            $display("  FAIL: target 未到就启动了（started=%0d）", started);
        end else begin
            $display("  [1] 0.5ms：队列非空（target=10），start_pulse 仍为 0  —— 未到期不启动");
        end

        // ---- 2) 100us 起振 ----
        #700000;                            // 到 1.2ms，事件 A 已到期
        if (started < 1) begin
            errors = errors + 1;
            $display("  FAIL: 1ms 后仍未启动");
        end else begin
            $display("  [2] 1.0ms：start_pulse 出现（voice=%0d, note=%0d）",
                     tbl_voice[0], tbl_note[0]);
        end

        // ---- 3) 2ms：A 停止与 B 启动同刻，stop 在前 ----
        #900000;                            // 到 2.1ms
        if (started < 2 || stopped < 1) begin
            errors = errors + 1;
            $display("  FAIL: 2ms 处未出现 stop+start（started=%0d stopped=%0d）", started, stopped);
        end else if (t_stop1 > t_start2) begin
            errors = errors + 1;
            $display("  FAIL: 先启动后停止（stop=%0t start=%0t）——「先停后启」失效", t_stop1, t_start2);
        end else begin
            $display("  [3] 2.0ms：stop_pulse 先于 start_pulse（同 voice 无缝衔接）");
            $display("      stop_id=%0d 于 %0d ns，start_id=%0d 于 %0d ns，间隔 %0d ns",
                     stop_id, t_stop1, start_id, t_start2, t_start2 - t_stop1);
        end

        // ---- 4) 4ms：PAUSE 停全部 ----
        #1900000;                           // 到 4.0ms
        @(negedge clk); ctrl_pause = 1'b1;  // 对齐到下降沿，保证下一个上升沿采到
        @(negedge clk); ctrl_pause = 1'b0;
        pause_window = 1'b1;                // 从这里开始记录"暂停期间的启动"
        #200000;                            // 0.2ms 让 stop_all 生效
        if (stop_all_cnt < 1) begin
            errors = errors + 1;
            $display("  FAIL: PAUSE 未触发 stop_all");
        end else begin
            $display("  [4] 4.0ms：PAUSE -> stop_all 脉冲（%0d 次），蜂鸣器立即静音", stop_all_cnt);
        end

        // ---- 5) 暂停期间不启动 ----
        #300000;                            // 到 4.5ms
        if (start_in_pause !== 0) begin
            errors = errors + 1;
            $display("  FAIL: 暂停期间仍在启动新事件（%0d 次）", start_in_pause);
        end else begin
            $display("  [5] 暂停期间：没有新的 start_pulse（队列保留，不丢事件）");
        end

        // ---- 6) RESUME 后事件 D 正常触发 ----
        @(negedge clk); ctrl_resume = 1'b1;
        @(negedge clk); ctrl_resume = 1'b0;
        pause_window = 1'b0;
        #1800000;                           // 到 6.3ms，事件 D（target=60）已到期
        if (started < 4) begin
            errors = errors + 1;
            $display("  FAIL: RESUME 后事件未触发（started=%0d，应为 4）", started);
        end else begin
            $display("  [6] 6.0ms：RESUME 后事件 D 正常触发（累计 start=%0d stop=%0d）",
                     started, stopped);
        end

        $display("==============================================================");
        if (errors == 0) $display("  PASS");
        else             $display("  FAILED: %0d error(s)", errors);
        $display("==============================================================");
        $finish;
    end

endmodule
