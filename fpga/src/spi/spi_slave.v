// spi_slave: SPI Mode 0 从机（CPOL=0, CPHA=0），字节级多字节收发。
// - SCLK 上升沿采样 MOSI，8 bit 后 push 到 rx_fifo（独立 rx_bit_cnt）。
// - CS 下降沿立即把第一个 bit(MSB) 放到 MISO；此后每个 SCLK 下降沿输出下一个 bit。
//   第 8 个 SCLK 下降沿输出下一字节的 MSB（tx_bit_cnt 0~7 对应 CS 后的 8 个下降沿）。
// - CS 拉高结束事务。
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
    input  wire [7:0]  tx_byte,
    // 诊断字节：tx_fifo 空时输出（用于调试 parser 状态）
    input  wire [7:0]  diag_byte
);
    // 两级同步
    reg sclk_s1, sclk_s2;
    reg mosi_s1, mosi_s2;
    reg cs_s1,   cs_s2;
    always @(posedge clk) begin
        if (rst) begin
            // CS 空闲高（PULLUP），同步器复位值必须与之匹配，
            // 否则上电后第一次 CS 下降沿不会触发 cs_fall。
            sclk_s1 <= 1'b0; sclk_s2 <= 1'b0;
            mosi_s1 <= 1'b0; mosi_s2 <= 1'b0;
            cs_s1   <= 1'b1; cs_s2   <= 1'b1;
        end else begin
            sclk_s1 <= sclk; sclk_s2 <= sclk_s1;
            mosi_s1 <= mosi; mosi_s2 <= mosi_s1;
            cs_s1   <= cs;   cs_s2   <= cs_s1;
        end
    end
    wire sclk_rise = sclk_s1 & ~sclk_s2;
    wire sclk_fall = ~sclk_s1 & sclk_s2;
    wire cs_fall   = ~cs_s1 & cs_s2;
    wire cs_rise   = cs_s1 & ~cs_s2;

    // RX
    reg [2:0] rx_bit_cnt;
    reg [7:0] rx_shift;
    // TX：tx_shift 保存"剩余 bits 左对齐"（bit7 是下一个要输出的 bit）
    reg [2:0] tx_bit_cnt;
    reg [7:0] tx_shift;

    always @(posedge clk) begin
        if (rst) begin
            rx_bit_cnt <= 0; rx_shift <= 0;
            tx_bit_cnt <= 0; tx_shift <= 0;
            rx_push  <= 1'b0;
            tx_pop   <= 1'b0;
            miso     <= 1'b0;
        end else begin
            rx_push <= 1'b0;
            tx_pop  <= 1'b0;

            // 事务开始：CS 下降沿立即输出第一个字节的 MSB
            if (cs_fall) begin
                rx_bit_cnt <= 0; rx_shift <= 0;
                tx_bit_cnt <= 0;
                if (!tx_empty) begin
                    tx_shift <= {tx_byte[6:0], 1'b0};  // 预左移：bit6..0 移到 bit7..1
                    miso     <= tx_byte[7];            // 立即输出 MSB
                    tx_pop   <= 1'b1;
                end else begin
                    tx_shift <= {diag_byte[6:0], 1'b0}; // 诊断字节 << 1
                    miso     <= diag_byte[7];           // 诊断字节 MSB
                end
            end

            // 事务结束
            if (cs_rise) begin
                rx_bit_cnt <= 0; rx_shift <= 0;
                tx_bit_cnt <= 0; tx_shift <= 0;
                miso <= 1'b0;
            end

            if (!cs_s1) begin
                // RX：上升沿采样 MOSI
                if (sclk_rise) begin
                    rx_shift <= {rx_shift[6:0], mosi_s1};
                    if (rx_bit_cnt == 3'd7) begin
                        rx_byte  <= {rx_shift[6:0], mosi_s1};
                        rx_push  <= 1'b1;
                        rx_bit_cnt <= 0;
                    end else begin
                        rx_bit_cnt <= rx_bit_cnt + 1'b1;
                    end
                end
                // TX：下降沿输出下一个 bit
                if (sclk_fall) begin
                    if (tx_bit_cnt == 3'd7) begin
                        // 第 8 个下降沿：输出下一字节的 MSB
                        if (!tx_empty) begin
                            miso     <= tx_byte[7];
                            tx_shift <= {tx_byte[6:0], 1'b0};
                            tx_pop   <= 1'b1;
                        end else begin
                            miso     <= diag_byte[7];
                            tx_shift <= {diag_byte[6:0], 1'b0};
                        end
                        tx_bit_cnt <= 0;
                    end else begin
                        miso <= tx_shift[7];
                        tx_shift <= {tx_shift[6:0], 1'b0};
                        tx_bit_cnt <= tx_bit_cnt + 1'b1;
                    end
                end
            end else begin
                miso <= 1'b0;
            end
        end
    end
endmodule
