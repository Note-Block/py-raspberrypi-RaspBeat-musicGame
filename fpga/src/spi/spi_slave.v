// spi_slave: SPI Mode 0 从机（CPOL=0, CPHA=0），字节级多字节收发。
// - SCLK 上升沿采样 MOSI，8 bit 后 push 到 rx_fifo（独立 rx_bit_cnt）。
// - TX：当前字节完整保存在 tx_reg（bit(7-cnt) 输出），每发满 8 bit 才从
//   tx_fifo pop 下一个字节。事务在字节中间结束时（CS 提前拉高），未发完的
//   bit 保留（tx_hold_valid），下一事务从断点继续发送——保证 tx 字节流
//   跨事务边界连续、不丢 bit（修复"每事务多 pop/丢字节"导致返回包损坏）。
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
    // TX：tx_reg 保存当前输出字节；tx_bit_cnt = 已被主机采样（rise）的位数。
    // - cs_fall：呈现 bit(7-cnt)（该位将在 rise#1 被采样）；cnt==8 则先装载下一字节。
    // - sclk_fall：呈现 bit(7-cnt)（将在下一个 rise 被采样）；cnt==8 则装载下一字节。
    // - sclk_rise：cnt++（主机采样了当前呈现位）。
    // - cs_rise：不清 cnt——未采样的呈现位在下一次 cs_fall 时按 bit(7-cnt) 自动重发，
    //   字节流跨事务边界连续不丢 bit。
    reg [7:0] tx_reg;
    reg [3:0] tx_bit_cnt;
    reg       tx_pending;

    always @(posedge clk) begin
        if (rst) begin
            rx_bit_cnt <= 0; rx_shift <= 0;
            tx_reg <= 0; tx_bit_cnt <= 0; tx_pending <= 0;
            rx_push  <= 1'b0;
            tx_pop   <= 1'b0;
            miso     <= 1'b0;
        end else begin
            rx_push <= 1'b0;
            tx_pop  <= 1'b0;

            // 事务开始：CS 下降沿呈现当前字节的下一个位
            if (cs_fall) begin
                rx_bit_cnt <= 0; rx_shift <= 0;
                if (!tx_pending || tx_bit_cnt == 4'd8) begin
                    // 首个字节 / 上一字节已全部被采样：装载新字节并呈现 bit7
                    if (!tx_empty) begin
                        tx_reg <= tx_byte;
                        tx_pop  <= 1'b1;
                    end else begin
                        tx_reg <= diag_byte;
                    end
                    tx_pending <= 1'b1;
                    tx_bit_cnt <= 4'd0;
                    miso <= (!tx_empty) ? tx_byte[7] : diag_byte[7];
                end else begin
                    // 继续呈现未采样位（含上次事务结束时未采样的位）
                    miso <= tx_reg[7 - tx_bit_cnt[2:0]];
                end
            end

            // 事务结束：保留 cnt/pending，未采样位下次重发
            if (cs_rise) begin
                rx_bit_cnt <= 0; rx_shift <= 0;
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
                    // TX：该 rise 采样了当前呈现位
                    if (tx_pending && tx_bit_cnt != 4'd8)
                        tx_bit_cnt <= tx_bit_cnt + 1'b1;
                end
                // TX：下降沿呈现下一位
                if (sclk_fall) begin
                    if (tx_pending && tx_bit_cnt == 4'd8) begin
                        // 上一字节全部被采样：装载下一字节
                        if (!tx_empty) begin
                            tx_reg <= tx_byte;
                            tx_pop  <= 1'b1;
                        end else begin
                            tx_reg <= diag_byte;
                        end
                        tx_bit_cnt <= 4'd0;
                        miso <= (!tx_empty) ? tx_byte[7] : diag_byte[7];
                    end else begin
                        miso <= tx_reg[7 - tx_bit_cnt[2:0]];
                    end
                end
            end else begin
                miso <= 1'b0;
            end
        end
    end
endmodule
