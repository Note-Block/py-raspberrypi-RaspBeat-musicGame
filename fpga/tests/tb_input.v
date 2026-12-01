// tb_input: 消抖 + 边沿检测。
// 一次按下（带抖动）只产生 1 个 DOWN，一次释放（带抖动）只产生 1 个 UP。
`timescale 1ns / 1ps
module tb_input;
    reg  clk, rst, key;
    reg  tick_pulse = 1'b0;
    wire key_sync;
    wire stable, down, up;

    input_sync u_sync(.clk(clk), .d(key), .q(key_sync));
    debounce #(.N(50)) u_deb(.clk(clk), .rst(rst), .tick_pulse(tick_pulse),
                             .in(key_sync), .out(stable));
    edge_detector u_edge(.clk(clk), .rst(rst), .in(stable), .down(down), .up(up));

    initial clk = 0;
    always #5 clk = ~clk;

    // 100us 一个 tick_pulse（模拟 system_timer）。高电平保持 100ns，
    // 保证在 10ns 周期的 clk 上一定能被采到（真实硬件里它是同步寄存器输出）。
    always begin
        #100000 tick_pulse = 1'b1;
        #100    tick_pulse = 1'b0;
    end

    integer down_count, up_count;
    integer errors;

    initial begin
        clk = 0;
        down_count = 0;
        up_count = 0;
        errors = 0;
        key = 0;
        rst = 1;
        #20 rst = 0;
        #100000;

        // 按下，带抖动（每段 10ns，远短于 5ms 消抖窗）
        key = 1; #10 key = 0; #10 key = 1; #10 key = 0; #10 key = 1;
        #600000;                        // 6ms > 5ms 消抖
        if (stable !== 1'b1) begin
            errors = errors + 1;
            $display("FAIL: 按下 6ms 后 stable 仍为 %b（应为 1）", stable);
        end

        // 释放，带抖动
        key = 0; #10 key = 1; #10 key = 0;
        #600000;
        if (stable !== 1'b0) begin
            errors = errors + 1;
            $display("FAIL: 释放 6ms 后 stable 仍为 %b（应为 0）", stable);
        end

        if (down_count != 1) begin
            errors = errors + 1;
            $display("FAIL: DOWN 脉冲 %0d 次（应为 1）", down_count);
        end
        if (up_count != 1) begin
            errors = errors + 1;
            $display("FAIL: UP 脉冲 %0d 次（应为 1）", up_count);
        end

        if (errors == 0) $display("PASS  (down=%0d up=%0d)", down_count, up_count);
        else             $display("FAILED: %0d error(s)", errors);
        $finish;
    end

    always @(posedge clk) begin
        if (down) down_count = down_count + 1;
        if (up)   up_count   = up_count + 1;
    end
endmodule
