// tb_input: 消抖 + 边沿。一次按下只产生一个 DOWN，一次释放只产生一个 UP。
`timescale 1ns / 1ps
module tb_input;
    reg clk, rst, tick_pulse, key;
    wire stable, down, up;

    input_sync u_sync(.clk(clk), .d(key), .q(key_sync));
    debounce #(.N(50)) u_deb(.clk(clk), .rst(rst), .tick_pulse(tick_pulse),
                             .in(key_sync), .out(stable));
    edge_detector u_edge(.clk(clk), .rst(rst), .in(stable), .down(down), .up(up));

    initial clk = 0;
    always #5 clk = ~clk;

    // 100us tick pulse 模拟
    always begin
        #100000 tick_pulse = 1; #10 tick_pulse = 0;
    end

    integer down_count, up_count;
    initial begin
        clk = 0;
        down_count = 0; up_count = 0;
        tick_pulse = 0; key = 0; rst = 1;
        #20 rst = 0;
        #100000;
        // 按下（带抖动）
        key = 1; #10 key = 0; #10 key = 1; #10 key = 0; #10 key = 1;
        // 等待稳定 5ms
        #600000;
        // 释放
        key = 0; #10 key = 1; #10 key = 0;
        #600000;
        $display("down=%0d up=%0d", down_count, up_count);
        $finish;
    end

    always @(posedge clk) begin
        if (down) down_count = down_count + 1;
        if (up) up_count = up_count + 1;
    end
endmodule
