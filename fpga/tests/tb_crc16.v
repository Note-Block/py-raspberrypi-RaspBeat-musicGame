// tb_crc16: 验证 CRC-16/CCITT-FALSE。测试向量 "123456789" -> 0x29B1。
`timescale 1ns / 1ps
module tb_crc16;
    reg clk, rst, init, valid;
    reg [7:0] data;
    wire [15:0] crc;

    crc16 u(.clk(clk), .rst(rst), .init(init), .data(data), .valid(valid), .crc(crc));

    initial clk = 0;
    always #5 clk = ~clk;

    reg [7:0] msg [0:8];
    integer i;

    initial begin
        rst = 1; init = 0; valid = 0; data = 0;
        #20 rst = 0;
        init = 1; #10 init = 0;   // 复位 CRC 到 0xFFFF

        msg[0] = "1"; msg[1] = "2"; msg[2] = "3"; msg[3] = "4";
        msg[4] = "5"; msg[5] = "6"; msg[6] = "7"; msg[7] = "8"; msg[8] = "9";
        for (i = 0; i < 9; i = i + 1) begin
            @(negedge clk);
            data = msg[i]; valid = 1;
            @(negedge clk);
            valid = 0;
        end
        #20;
        if (crc == 16'h29B1) $display("PASS: crc=%h", crc);
        else $display("FAIL: crc=%h expected 29B1", crc);
        $finish;
    end
endmodule
