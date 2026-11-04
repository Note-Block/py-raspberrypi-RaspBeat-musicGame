// tb_audio_scheduler: 到 target 才启动 voice，到 duration 关闭；
// PAUSE 时停全部 Voice（暂停中不发声、不启动新事件），事件队列保留，
// RESUME 后 game_tick 继续，后续事件照常触发。
`timescale 1ns / 1ps
module tb_audio_scheduler;
    reg clk, rst;
    reg [31:0] game_tick;
    reg fifo_empty;
    reg [31:0] ev_target; reg [2:0] ev_voice; reg [6:0] ev_note; reg [31:0] ev_dur;
    wire fifo_pop;
    wire start_pulse; wire [2:0] start_id; wire [6:0] start_note;
    wire stop_pulse; wire [2:0] stop_id; wire stop_all;
    reg ctrl_stop_all;
    reg ctrl_pause;
    reg ctrl_resume;
    reg ctrl_start;

    audio_scheduler u(.clk(clk), .rst(rst), .game_tick(game_tick),
        .fifo_empty(fifo_empty), .ev_target(ev_target), .ev_voice(ev_voice),
        .ev_note(ev_note), .ev_dur(ev_dur), .fifo_pop(fifo_pop),
        .start_pulse(start_pulse), .start_id(start_id), .start_note(start_note),
        .stop_pulse(stop_pulse), .stop_id(stop_id), .stop_all(stop_all),
        .ctrl_stop_all(ctrl_stop_all), .ctrl_pause(ctrl_pause),
        .ctrl_resume(ctrl_resume), .ctrl_start(ctrl_start));

    initial clk = 0;
    always #5 clk = ~clk;

    integer started, stopped, stop_all_cnt, pops, errors;

    always @(posedge clk) begin
        if (start_pulse) started = started + 1;
        if (stop_pulse)  stopped = stopped + 1;
        if (stop_all)    stop_all_cnt = stop_all_cnt + 1;
        if (fifo_pop)    pops = pops + 1;
    end

    task expect_int(input integer actual, input integer want, input [255:0] msg);
        begin
            if (actual != want) begin
                $display("FAIL: %0s (got %0d, want %0d)", msg, actual, want);
                errors = errors + 1;
            end
        end
    endtask

    // 模拟 1 深度 FIFO：推到目标时间后 pop，随后置空
    task enqueue(input [31:0] tgt, input [2:0] voice, input [6:0] note, input [31:0] dur);
        begin
            ev_target = tgt; ev_voice = voice; ev_note = note; ev_dur = dur;
            fifo_empty = 0;
            game_tick = tgt;
            #20;
            fifo_empty = 1;   // 已被 scheduler pop
        end
    endtask

    initial begin
        started = 0; stopped = 0; stop_all_cnt = 0; pops = 0; errors = 0;
        rst = 1; fifo_empty = 1; ctrl_stop_all = 0; ctrl_pause = 0; ctrl_resume = 0;
        ctrl_start = 0;
        game_tick = 0;
        ev_target = 10000; ev_voice = 3; ev_note = 69; ev_dur = 1500;
        #20 rst = 0;
        #10;

        // 1) game_tick < target -> 不启动
        fifo_empty = 0; game_tick = 5000; #20;
        expect_int(started, 0, "fired early");
        fifo_empty = 1;

        // 2) 到 target -> 启动
        enqueue(10000, 3, 69, 1500);
        expect_int(started, 1, "not started at target");

        // 3) 到 target+duration -> 关闭
        game_tick = 11500; #20;
        expect_int(stopped, 1, "not stopped at duration");

        // 4) 长音启动后暂停：应立即停全部 Voice
        enqueue(20000, 5, 72, 8000);
        expect_int(started, 2, "second note not started");

        ctrl_pause = 1; #20; ctrl_pause = 0;
        expect_int(stop_all_cnt, 1, "pause did not stop all voices");

        // 5) 暂停中 game_tick 冻结：不得启动新事件
        repeat (5) begin game_tick = 20000; #20; end
        expect_int(started, 2, "started during pause");

        // 6) RESUME 后恢复正常调度：新事件照常触发
        ctrl_resume = 1; #20; ctrl_resume = 0;
        enqueue(26000, 6, 74, 1000);
        expect_int(started, 3, "not resumed after pause");

        // 7) 恢复后到 duration 仍能正常关闭
        game_tick = 27000; #20;
        expect_int(stopped, 2, "not stopped after resume");

        // 8) REPLAY 场景：PAUSE -> START_GAME（不发 RESUME）也必须解除暂停
        ctrl_pause = 1; #20; ctrl_pause = 0;
        game_tick = 30000; #20;
        expect_int(started, 3, "started while paused again");
        ctrl_start = 1; #20; ctrl_start = 0;
        enqueue(30000, 7, 76, 1000);
        expect_int(started, 4, "no sound after replay (pause stuck)");

        if (errors == 0) $display("PASS");
        else             $display("FAILED: %0d error(s)", errors);
        $finish;
    end
endmodule
