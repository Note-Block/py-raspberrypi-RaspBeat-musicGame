// tb_spi: 仿真 spi_slave + tx_fifo，模拟 Pi 发 PING 的 SPI 时序。
// 观察 tx_fifo 的 rd_ptr 和 MISO 输出。
`timescale 1ns / 1ps
module tb_spi;

    reg clk = 0;
    reg rst = 1;
    reg sclk = 0;
    reg mosi = 0;
    reg cs = 1;
    wire miso;

    wire rx_push;
    wire [7:0] rx_byte;
    wire tx_pop;
    wire tx_empty;
    wire [7:0] tx_byte;

    spi_slave u_spi(.clk(clk), .rst(rst), .sclk(sclk), .mosi(mosi), .cs(cs),
                    .miso(miso), .rx_push(rx_push), .rx_byte(rx_byte),
                    .tx_pop(tx_pop), .tx_empty(tx_empty), .tx_byte(tx_byte),
                    .diag_byte(8'hAA));

    tx_fifo u_txf(.clk(clk), .rst(rst), .push(1'b0), .din(8'h52),  // push 由测试注入
                  .pop(tx_pop), .dout(tx_byte), .empty(tx_empty), .full());

    // 100MHz
    always #5 clk = ~clk;

    // 测试：模拟一次 xfer（发 13 字节 PING，SCLK 100kHz）
    integer i, b;
    reg [7:0] pkt [0:12];
    initial begin
        pkt[0] = 8'h52; pkt[1] = 8'h50; pkt[2] = 8'h01; pkt[3] = 8'h01;
        pkt[4] = 8'h00; pkt[5] = 8'h00; pkt[6] = 8'h00; pkt[7] = 8'h01;
        pkt[8] = 8'h00; pkt[9] = 8'h00; pkt[10] = 8'h00; pkt[11] = 8'h36; pkt[12] = 8'hC2;
    end

    // 主测试流程
    initial begin
        #100 rst = 0;
        #1000;  // 复位释放后等待

        // xfer 1: CS 拉低，发 13 字节
        cs = 0;
        #2000;
        for (b = 0; b < 13; b = b + 1) begin
            for (i = 0; i < 8; i = i + 1) begin
                mosi = pkt[b][7 - i];
                #2500;          // 半个 SCLK 周期（100kHz = 10us = 10000ns）
                sclk = 1;       // 上升沿
                #2500;
                sclk = 0;       // 下降沿
                #2500;
            end
        end
        cs = 1;  // CS 拉高
        #10000;

        // xfer 2: drain，发 0x00
        cs = 0;
        #2000;
        for (b = 0; b < 16; b = b + 1) begin
            mosi = 0;
            for (i = 0; i < 8; i = i + 1) begin
                #2500;
                sclk = 1;
                #2500;
                sclk = 0;
                #2500;
            end
        end
        cs = 1;
        #10000;
        $finish;
    end

    // 监控 tx_fifo rd_ptr 和 pop
    initial begin
        $monitor("%0t: tx_pop=%b tx_empty=%b rd_ptr=%0d", $time, tx_pop, tx_empty, u_txf.rd_ptr);
    end

endmodule
