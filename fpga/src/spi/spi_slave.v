// spi_slave: SPI Mode 0 从机（CPOL=0, CPHA=0），字节级。
// - 上升沿采样 MOSI，8 bit 后 push 到 rx_fifo。
// - 下降沿驱动 MISO，字节从 tx_fifo 取出；tx 空则输出 0。
// - CS 拉高表示事务结束。
`timescale 1ns / 1ps
module spi_slave(
    input  wire        clk,
    input  wire        rst,
    input  wire        sclk,
    input  wire        mosi,
    input  wire        cs,
    output reg         miso,
    // rx fifo（MOSI 收字节）
    output reg         rx_push,
    output reg  [7:0]  rx_byte,
    // tx fifo（MISO 发字节）
    output reg         tx_pop,
    input  wire        tx_empty,
    input  wire [7:0]  tx_byte
);
    // 同步
    reg sclk_q1, sclk_q2;
    reg mosi_q1, mosi_q2;
    reg cs_q1,   cs_q2;
    always @(posedge clk) begin
        sclk_q1 <= sclk; sclk_q2 <= sclk_q1;
        mosi_q1 <= mosi; mosi_q2 <= mosi_q1;
        cs_q1   <= cs;   cs_q2   <= cs_q1;
    end
    wire sclk_rise = sclk_q1 && !sclk_q2;
    wire sclk_fall = !sclk_q1 && sclk_q2;
    wire cs_rise   = cs_q1 && !cs_q2;

    reg [2:0] bit_cnt;
    reg [7:0] rx_shift;
    reg [7:0] tx_shift;
    reg       tx_busy;

    always @(posedge clk) begin
        if (rst) begin
            bit_cnt <= 0;
            rx_shift <= 0;
            tx_shift <= 0;
            tx_busy  <= 1'b0;
            rx_push  <= 1'b0;
            rx_byte  <= 0;
            tx_pop   <= 1'b0;
            miso     <= 1'b0;
        end else begin
            rx_push <= 1'b0;
            tx_pop  <= 1'b0;

            if (cs_rise) begin
                // 事务结束，丢弃半字节；tx 状态复位
                bit_cnt <= 0;
                tx_busy <= 1'b0;
            end

            if (!cs_q1) begin
                // 下降沿驱动 MISO；字节开始时从 tx_fifo 预取
                if (sclk_fall) begin
                    if (!tx_busy) begin
                        if (!tx_empty) begin
                            tx_shift <= tx_byte;
                            tx_pop <= 1'b1;
                            tx_busy <= 1'b1;
                        end else begin
                            tx_shift <= 8'h00;
                            tx_busy <= 1'b1;
                        end
                    end else begin
                        tx_shift <= {tx_shift[6:0], 1'b0};
                    end
                    miso <= tx_shift[7];
                end

                // 上升沿采样 MOSI
                if (sclk_rise) begin
                    rx_shift <= {rx_shift[6:0], mosi_q1};
                    if (bit_cnt == 3'd7) begin
                        rx_byte <= {rx_shift[6:0], mosi_q1};
                        rx_push <= 1'b1;
                        bit_cnt <= 0;
                    end else begin
                        bit_cnt <= bit_cnt + 1'b1;
                    end
                end
            end else begin
                miso <= 1'b0;
            end
        end
    end
endmodule
