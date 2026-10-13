// tb_audio_scheduler: 到 target 才启动 voice，到 duration 关闭。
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

    audio_scheduler u(.clk(clk), .rst(rst), .game_tick(game_tick),
        .fifo_empty(fifo_empty), .ev_target(ev_target), .ev_voice(ev_voice),
        .ev_note(ev_note), .ev_dur(ev_dur), .fifo_pop(fifo_pop),
        .start_pulse(start_pulse), .start_id(start_id), .start_note(start_note),
        .stop_pulse(stop_pulse), .stop_id(stop_id), .stop_all(stop_all),
        .ctrl_stop_all(ctrl_stop_all));

    initial clk = 0;
    always #5 clk = ~clk;

    integer started, stopped;
    initial begin
        started = 0; stopped = 0;
        clk = 0;
        rst = 1; fifo_empty = 1; ctrl_stop_all = 0; game_tick = 0;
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
        $display("PASS");
        $finish;
    end

    always @(posedge clk) begin
        if (start_pulse) started = started + 1;
        if (stop_pulse) stopped = stopped + 1;
    end
endmodule
