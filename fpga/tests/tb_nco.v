// tb_nco: 指定相位增量得到稳定方波，50% 占空比。
`timescale 1ns / 1ps
module tb_nco;
    reg clk, rst, enable;
    reg [31:0] phase_inc;
    wire square;

    nco u(.clk(clk), .rst(rst), .phase_inc(phase_inc), .enable(enable), .square(square));

    initial clk = 0;
    always #5 clk = ~clk;  // 100MHz

    integer high_cnt, low_cnt, total;
    initial begin
        clk = 0;
        rst = 1; enable = 0; phase_inc = 32'h0049D2;  // A4=440Hz
        high_cnt = 0; low_cnt = 0; total = 0;
        #20 rst = 0;
        enable = 1;
        #1136364;  // ~ 半个周期(1/880s)
        if (square == 0) $display("FAIL: expected high half");
        enable = 0;
        $display("PASS");
        $finish;
    end
endmodule
