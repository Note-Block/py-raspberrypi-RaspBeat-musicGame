// tb_audio_scheduler: 到 target 才启动 voice，到 duration 关闭；
// PAUSE 时停全部 Voice（不在暂停中发声），事件队列保留，恢复后照常触发。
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

    audio_scheduler u(.clk(clk), .rst(rst), .game_tick(game_tick),
        .fifo_empty(fifo_empty), .ev_target(ev_target), .ev_voice(ev_voice),
        .ev_note(ev_note), .ev_dur(ev_dur), .fifo_pop(fifo_pop),
        .start_pulse(start_pulse), .start_id(start_id), .start_note(start_note),
        .stop_pulse(stop_pulse), .stop_id(stop_id), .stop_all(stop_all),
        .ctrl_stop_all(ctrl_stop_all), .ctrl_pause(ctrl_pause),
        .ctrl_resume(ctrl_resume));

    initial clk = 0;
    always #5 clk = ~clk;

    integer started, stopped, stop_all_cnt, pops;
    initial begin
        started = 0; stopped = 0; stop_all_cnt = 0; pops = 0;
        clk = 0;
        rst = 1; fifo_empty = 1; ctrl_stop_all = 0; ctrl_pause = 0; ctrl_resume = 0;
        game_tick = 0;
        ev_target = 10000; ev_voice = 3; ev_note = 69; ev_dur = 1500;
        #20 rst = 0;
        #10 fifo_empty = 0;
        // game_tick < target -> 不启动
        game_tick = 5000; #20;
        if (started != 0) $display("FAIL: fired early");
        // 到 target -> 启动
        game_tick = 10000; #20;
        if (started != 1) $display("FAIL: not started at target");
        // 到 target+duration -> 关闭
        game_tick = 11500; #20;
        if (stopped != 1) $display("FAIL: not stopped at duration");

        // ---- PAUSE：停全部 Voice，但不 pop 事件队列 ----
        fifo_empty = 0; ev_target = 20000; ev_voice = 5; ev_note = 72; ev_dur = 8000;
        game_tick = 20000; #20;
        if (started != 2) $display("FAIL: second note not started");
        // 暂停（game_tick 冻结在 20000）：应立即 stop_all，且暂停中不再 start
        ctrl_pause = 1; #20; ctrl_pause = 0;
        if (stop_all_cnt != 1) $display("FAIL: pause did not stop all voices");
        fifo_empty = 1;
        repeat (5) begin game_tick = 20000; #20; end   // 暂停中时间冻结
        if (started != 2) $display("FAIL: started during pause");
        // 恢复：game_tick 继续，新事件照常触发
        ctrl_resume = 1; #20; ctrl_resume = 0;
        fifo_empty = 0; ev_target = 26000; ev_voice = 6; ev_note = 74; ev_dur = 1000;
        game_tick = 26000; #20;
        if (started != 3) $display("FAIL: not resumed after pause");
        $display("PASS");
        $finish;
    end

    always @(posedge clk) begin
        if (start_pulse) started = started + 1;
        if (stop_pulse) stopped = stopped + 1;
        if (stop_all) stop_all_cnt = stop_all_cnt + 1;
        if (fifo_pop) pops = pops + 1;
    end
endmodule
