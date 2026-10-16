// packet_parser: 从 SPI 收到的字节流解析出命令包。
// 检查 MAGIC/VERSION/LENGTH/CRC；输出结构化 command。
// CRC 范围：VERSION..PAYLOAD 末尾（MAGIC 不纳入）。
`timescale 1ns / 1ps
module packet_parser(
    input  wire        clk,
    input  wire        rst,
    input  wire [7:0]  rx_byte,
    input  wire        rx_valid,
    // 解析结果
    output reg         pkt_valid,      // 完整合法包解析完成（单周期脉冲）
    output reg  [7:0]  pkt_type,
    output reg  [7:0]  pkt_flags,
    output reg  [31:0] pkt_sequence,
    output reg         payload_valid,  // payload 字节流
    output reg  [7:0]  payload_byte,
    output reg  [7:0]  error_code,     // 0=无 1=magic 2=version 3=crc 4=length
    output reg         error_valid
);
    localparam MAGIC0 = 8'h52;
    localparam MAGIC1 = 8'h50;
    localparam VERSION = 8'h01;

    localparam [3:0] S_IDLE    = 0;
    localparam [3:0] S_MAGIC1  = 1;
    localparam [3:0] S_VER     = 2;
    localparam [3:0] S_TYPE    = 3;
    localparam [3:0] S_FLAGS   = 4;
    localparam [3:0] S_LEN0    = 5;
    localparam [3:0] S_LEN1    = 6;
    localparam [3:0] S_SEQ     = 7;
    localparam [3:0] S_PAYLOAD = 8;
    localparam [3:0] S_CRC0    = 9;
    localparam [3:0] S_CRC1    = 10;

    reg [3:0]  state;
    reg [7:0]  hdr_type, hdr_flags;
    reg [15:0] hdr_len;
    reg [31:0] hdr_seq;
    reg [1:0]  seq_cnt;
    reg [15:0] len_cnt;
    reg [15:0] rx_crc;
    reg        crc_init;
    reg        crc_valid;
    reg [7:0]  crc_byte;
    wire [15:0] crc_out;

    crc16 u_crc(.clk(clk), .rst(rst), .init(crc_init), .data(crc_byte), .valid(crc_valid), .crc(crc_out));

    always @(posedge clk) begin
        if (rst) begin
            state <= S_IDLE;
            pkt_valid <= 1'b0; payload_valid <= 1'b0;
            error_valid <= 1'b0; error_code <= 0;
            crc_init <= 1'b1; crc_valid <= 1'b0;
            seq_cnt <= 0; len_cnt <= 0;
            hdr_type <= 0; hdr_flags <= 0;
            hdr_len <= 0; hdr_seq <= 0;
            rx_crc <= 0;
        end else begin
            pkt_valid <= 1'b0;
            payload_valid <= 1'b0;
            error_valid <= 1'b0;
            crc_valid <= 1'b0;
            crc_init <= 1'b0;

            if (rx_valid) begin
                case (state)
                    S_IDLE: begin
                        if (rx_byte == MAGIC0) begin
                            state <= S_MAGIC1;
                        end
                    end
                    S_MAGIC1: begin
                        if (rx_byte == MAGIC1) begin
                            crc_init <= 1'b1;  // 复位 CRC，准备对 VERSION.. 计算
                            state <= S_VER;
                        end else begin
                            state <= S_IDLE;
                            error_code <= 1; error_valid <= 1'b1;
                        end
                    end
                    S_VER: begin
                        if (rx_byte == VERSION) begin
                            crc_valid <= 1'b1;  // VERSION 字节参与 CRC
                            crc_byte <= rx_byte;
                            state <= S_TYPE;
                        end else begin
                            state <= S_IDLE;
                            error_code <= 2; error_valid <= 1'b1;
                        end
                    end
                    S_TYPE: begin
                        hdr_type <= rx_byte;
                        crc_valid <= 1'b1; crc_byte <= rx_byte;
                        state <= S_FLAGS;
                    end
                    S_FLAGS: begin
                        hdr_flags <= rx_byte;
                        crc_valid <= 1'b1; crc_byte <= rx_byte;
                        state <= S_LEN0;
                    end
                    S_LEN0: begin
                        hdr_len[7:0] <= rx_byte;
                        crc_valid <= 1'b1; crc_byte <= rx_byte;
                        state <= S_LEN1;
                    end
                    S_LEN1: begin
                        hdr_len[15:8] <= rx_byte;
                        crc_valid <= 1'b1; crc_byte <= rx_byte;
                        state <= S_SEQ;
                    end
                    S_SEQ: begin
                        // 4 字节 sequence，little-endian 累加
                        hdr_seq <= hdr_seq | ({24'b0, rx_byte} << (8 * seq_cnt));
                        crc_valid <= 1'b1; crc_byte <= rx_byte;
                        if (seq_cnt == 2'd3) begin
                            seq_cnt <= 0;
                            if (hdr_len == 0) begin
                                state <= S_CRC0;
                            end else begin
                                len_cnt <= hdr_len - 1;
                                state <= S_PAYLOAD;
                            end
                        end else begin
                            seq_cnt <= seq_cnt + 1'b1;
                        end
                    end
                    S_PAYLOAD: begin
                        payload_byte <= rx_byte;
                        payload_valid <= 1'b1;
                        crc_valid <= 1'b1; crc_byte <= rx_byte;
                        if (len_cnt == 0) begin
                            state <= S_CRC0;
                        end else begin
                            len_cnt <= len_cnt - 1;
                        end
                    end
                    S_CRC0: begin
                        rx_crc[7:0] <= rx_byte;
                        state <= S_CRC1;
                    end
                    S_CRC1: begin
                        rx_crc[15:8] <= rx_byte;
                        // 完整 16 位 CRC = {高字节(当前 rx_byte), 低字节(S_CRC0 已存)}
                        if ({rx_byte, rx_crc[7:0]} == crc_out) begin
                            pkt_type <= hdr_type;
                            pkt_flags <= hdr_flags;
                            pkt_sequence <= hdr_seq;
                            pkt_valid <= 1'b1;
                        end else begin
                            error_code <= 3; error_valid <= 1'b1;
                        end
                        state <= S_IDLE;
                    end
                    default: state <= S_IDLE;
                endcase
            end
        end
    end
endmodule
