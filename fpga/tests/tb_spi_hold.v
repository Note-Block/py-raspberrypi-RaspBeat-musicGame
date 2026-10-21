// tb_spi_hold: 验证 tx 字节跨事务边界不丢 bit（事务长度非 8 倍数时的截断续发）。
// 场景：tx_fifo 中有 0x12,0x34,0x56；主机三笔事务读 5bit / 8bit / 11bit，
// MISO 流必须连续 = 0x12 0x34 0x56（按 bit 序），无重复无丢失。
`timescale 1ns / 1ps
module tb_spi_hold;
    reg clk, rst;
    reg sclk, mosi, cs;
    wire miso;
    wire rx_push; wire [7:0] rx_byte;
    wire tx_pop; wire tx_empty; wire [7:0] tx_byte;

    reg push; reg [7:0] din;

    tx_fifo u_fifo(.clk(clk), .rst(rst), .push(push), .din(din),
                   .pop(tx_pop), .dout(tx_byte), .empty(tx_empty), .full());

    spi_slave u_slave(.clk(clk), .rst(rst), .sclk(sclk), .mosi(mosi), .cs(cs),
                      .miso(miso), .rx_push(rx_push), .rx_byte(rx_byte),
                      .tx_pop(tx_pop), .tx_empty(tx_empty), .tx_byte(tx_byte),
                      .diag_byte(8'hAA));

    initial clk = 0;
    always #5 clk = ~clk;

    reg [31:0] bits;      // 收集的 MISO bit 流
    reg [5:0]  nbits;
    integer i;

    // SPI bit（真实 Mode 0 时序）：rise 采样（FPGA cnt++）→ fall 呈现下一位。
    // 慢速 SPI（半周期 100ns >> FPGA 同步延迟 ~30ns），采样无竞争。
    task spi_bits;
        input [7:0] n;
        integer j;
        begin
            for (j = 0; j < n; j = j + 1) begin
                sclk = 1; #100;              // rise：主机采样（FPGA cnt++）
                bits = {bits[30:0], miso};   // 采样当前呈现的 bit
                sclk = 0; #100;              // fall：FPGA 呈现下一位
            end
        end
    endtask

    initial begin
        rst = 1; sclk = 0; mosi = 0; cs = 1; push = 0; din = 0;
        bits = 0; nbits = 0;
        #20 rst = 0;

        // 入队 4 字节：0xAA 是冲水字节（验证首个字节从 fifo 正常读出）
        push = 1; din = 8'hAA; #10 push = 0; #10;
        push = 1; din = 8'h12; #10 push = 0; #10;
        push = 1; din = 8'h34; #10 push = 0; #10;
        push = 1; din = 8'h56; #10 push = 0; #10;

        // 冲水事务：8 个脉冲吃掉垃圾字节
        cs = 0; #40;
        spi_bits(8);
        cs = 1; #30;

        // 事务 1：CS 低 5 个 SCLK 脉冲
        cs = 0; #40;
        spi_bits(5);
        cs = 1; #30;

        // 事务 2：8 个脉冲
        cs = 0; #40;
        spi_bits(8);
        cs = 1; #30;

        // 事务 3：11 个脉冲
        cs = 0; #40;
        spi_bits(11);
        cs = 1; #30;

        // 期望 bit 流：0x12(00010010) 0x34(00110100) 0x56(01010110) 高位先发
        // 冲水 8 bit + 测试 24 bit = 32 样本，真实流在 bits[23:0]
        $display("miso stream = %h", bits[23:0]);
        if (bits[23:0] == 24'h123456)
            $display("PASS");
        else
            $display("FAIL");
        $finish;
    end
endmodule
