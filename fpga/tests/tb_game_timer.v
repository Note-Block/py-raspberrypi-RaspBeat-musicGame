// tb_game_timer: start=0 / pause 不增长 / resume 继续 / reset 清零。
`timescale 1ns / 1ps
module tb_game_timer;
    reg clk, rst, tick_pulse, start, pause, resume, stop;
    wire [31:0] game_tick;
    wire running;

    game_timer u(.clk(clk), .rst(rst), .tick_pulse(tick_pulse),
                 .start(start), .pause(pause), .resume(resume), .stop(stop),
                 .game_tick(game_tick), .running(running));

    initial clk = 0;
    always #5 clk = ~clk;

    task pulse;
        begin tick_pulse = 1; #10 tick_pulse = 0; #10; end
    endtask

    initial begin
        rst = 1; start = 0; pause = 0; resume = 0; stop = 0; tick_pulse = 0;
        #20 rst = 0;
        // start -> 0 且 running
        start = 1; #10 start = 0; #10;
        if (game_tick != 0 || running != 1) $display("FAIL: start");
        pulse; pulse; pulse;
        if (game_tick != 3) $display("FAIL: tick advance");
        // pause -> 不增长
        pause = 1; #10 pause = 0; #10;
        pulse; pulse;
        if (game_tick != 3) $display("FAIL: pause");
        // resume -> 继续
        resume = 1; #10 resume = 0; #10;
        pulse;
        if (game_tick != 4) $display("FAIL: resume");
        // stop -> 清零
        stop = 1; #10 stop = 0; #10;
        if (game_tick != 0 || running != 0) $display("FAIL: stop");
        $display("PASS");
        $finish;
    end
endmodule
