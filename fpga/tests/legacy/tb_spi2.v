// tb_spi2: 模拟 PONG 在 PING 传输末尾写入 tx_fifo，观察是否被提前 pop。
`timescale 1ns / 1ps
module tb_spi2;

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

    reg tx_push_in;
    reg [7:0] tx_din;

    spi_slave u_spi(.clk(clk), .rst(rst), .sclk(sclk), .mosi(mosi), .cs(cs),
                    .miso(miso), .rx_push(rx_push), .rx_byte(rx_byte),
                    .tx_pop(tx_pop), .tx_empty(tx_empty), .tx_byte(tx_byte),
                    .diag_byte(8'hAA));

    tx_fifo u_txf(.clk(clk), .rst(rst), .push(tx_push_in), .din(tx_din),
                  .pop(tx_pop), .dout(tx_byte), .empty(tx_empty), .full());

    always #5 clk = ~clk;

    reg [7:0] pkt [0:12];
    integer i, b;
    initial begin
        pkt[0] = 8'h52; pkt[1] = 8'h50; pkt[2] = 8'h01; pkt[3] = 8'h01;
        pkt[4] = 8'h00; pkt[5] = 8'h00; pkt[6] = 8'h00; pkt[7] = 8'h01;
        pkt[8] = 8'h00; pkt[9] = 8'h00; pkt[10] = 8'h00; pkt[11] = 8'h36; pkt[12] = 8'hC2;
    end

    // 每个 SCLK 半周期 = 2500ns（100kHz 对应 10000ns 周期，但为加速用 7500ns 周期）
    // 实际上 100kHz = 10000ns 周期，半周期 5000ns。这里用 2500 太快，改 5000。
    // 为仿真速度，用 1000ns 半周期（500kHz）。
    task send_bit;
        input bitval;
        begin
            mosi = bitval;
            #1000;      // SCLK 低半周期
            sclk = 1;   // 上升沿
            #1000;
            sclk = 0;   // 下降沿
            #1000;
        end
    endtask

    task push_pong;
        begin
            // 依次 push 13 字节 PONG
            tx_din = 8'h52; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h50; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h01; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h02; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h00; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h00; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h00; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h00; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h00; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h00; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h00; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'hf7; tx_push_in = 1; #10; tx_push_in = 0; #20;
            tx_din = 8'h7c; tx_push_in = 1; #10; tx_push_in = 0; #20;
        end
    endtask

    initial begin
        tx_push_in = 0; tx_din = 0;
        #100 rst = 0;
        #1000;

        // 第一次 xfer：发 13 字节 PING
        cs = 0;
        #2000;
        for (b = 0; b < 13; b = b + 1) begin
            for (i = 0; i < 8; i = i + 1) begin
                send_bit(pkt[b][7 - i]);
            end
        end
        // 最后 1 字节传输期间 push PONG（模拟 PONG 在传输末尾写入）
        // 注意：上面循环已经发完 13 字节，这里在 CS 拉高前 push
        cs = 1;
        #1000;
        push_pong;
        #5000;

        // 第二次 xfer：drain 16 字节
        cs = 0;
        #2000;
        for (b = 0; b < 16; b = b + 1) begin
            for (i = 0; i < 8; i = i + 1) begin
                send_bit(1'b0);
            end
        end
        cs = 1;
        #10000;
        $finish;
    end

    initial begin
        $monitor("%0t: tx_pop=%b tx_empty=%b rd_ptr=%0d wr_ptr=%0d", $time, tx_pop, tx_empty, u_txf.rd_ptr, u_txf.wr_ptr);
    end

endmodule
