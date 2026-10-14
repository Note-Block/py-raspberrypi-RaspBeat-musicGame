// packet_builder: 构建 FPGA->Pi 返回包（PONG / INPUT_EVENT / STATUS / TIME_STATUS）。
// 字节流写入 tx_fifo；CRC 覆盖 VERSION..PAYLOAD（MAGIC 不纳入）。
`timescale 1ns / 1ps
module packet_builder(
    input  wire        clk,
    input  wire        rst,
    // 触发
    input  wire        send_pong,
    input  wire        send_input_event,
    input  wire [2:0]  ev_key,
    input  wire [1:0]  ev_type,      // 1=DOWN 2=UP
    input  wire [31:0] ev_game_tick,
    input  wire [31:0] ev_system_tick,
    input  wire [31:0] ev_seq,
    input  wire        send_time_status,
    input  wire [31:0] status_game_tick,
    input  wire [31:0] status_system_tick,
    input  wire [31:0] pkt_sequence, // 输出包 sequence（递增）
    // tx fifo
    output reg         tx_push,
    output reg  [7:0]  tx_byte,
    input  wire        tx_full,
    // 忙指示：state != S_IDLE（供顶层仲裁响应触发，避免脉冲丢失）
    output wire        busy
);
    localparam MAGIC0 = 8'h52;
    localparam MAGIC1 = 8'h50;
    localparam VERSION = 8'h01;
    localparam TYPE_PONG = 8'h02;
    localparam TYPE_INPUT_EVENT = 8'h11;
    localparam TYPE_TIME_STATUS = 8'h10;

    reg [3:0]  state;
    reg [7:0]  cur_type;
    reg [7:0]  cur_len;    // payload 长度
    reg [7:0]  idx;        // 字节索引
    reg [31:0] pl_seq;
    reg [2:0]  pl_key;
    reg [1:0]  pl_type;
    reg [31:0] pl_game, pl_sys, pl_evseq;

    reg        crc_init, crc_valid;
    reg [7:0]  crc_byte;
    wire [15:0] crc_out;

    crc16 u_crc(.clk(clk), .rst(rst), .init(crc_init), .data(crc_byte), .valid(crc_valid), .crc(crc_out));

    // 状态：0=IDLE, 1.. 输出字节序列
    localparam S_IDLE = 0;
    localparam S_MAGIC0 = 1;
    localparam S_MAGIC1 = 2;
    localparam S_VER = 3;
    localparam S_TYPE = 4;
    localparam S_FLAGS = 5;
    localparam S_LEN0 = 6;
    localparam S_LEN1 = 7;
    localparam S_SEQ = 8;   // 4 bytes
    localparam S_PAYLOAD = 9;
    localparam S_CRC0 = 10;  // 等待 crc_out 更新（1 周期）
    localparam S_CRC1 = 11;  // 输出 CRC 低字节
    localparam S_CRC2 = 12;  // 输出 CRC 高字节
    localparam S_PAD = 13;   // 前置填充字节（补偿 SPI 从机 1 字节偏移）

    reg [1:0] seq_i;
    reg [7:0] next_byte;
    reg       next_valid;

    assign busy = (state != S_IDLE);

    always @(*) begin
        next_byte = 8'h00;
        next_valid = 1'b0;
        case (state)
            S_PAD:    begin next_byte = 8'h00; next_valid = 1'b1; end  // 填充字节
            S_MAGIC0: begin next_byte = MAGIC0; next_valid = 1'b1; end
            S_MAGIC1: begin next_byte = MAGIC1; next_valid = 1'b1; end
            S_VER:    begin next_byte = VERSION; next_valid = 1'b1; end
            S_TYPE:   begin next_byte = cur_type; next_valid = 1'b1; end
            S_FLAGS:  begin next_byte = 8'h00; next_valid = 1'b1; end
            S_LEN0:   begin next_byte = cur_len[7:0]; next_valid = 1'b1; end
            S_LEN1:   begin next_byte = 8'h00; next_valid = 1'b1; end
            S_SEQ:    begin next_byte = pl_seq[8*seq_i +: 8]; next_valid = 1'b1; end
            S_PAYLOAD: begin
                // INPUT_EVENT payload: key(1) type(1) game(4 LE) sys(4 LE) seq(4 LE) = 14 bytes
                case (idx)
                    0: next_byte = {5'b0, pl_key};
                    1: next_byte = {6'b0, pl_type};
                    2: next_byte = pl_game[7:0];
                    3: next_byte = pl_game[15:8];
                    4: next_byte = pl_game[23:16];
                    5: next_byte = pl_game[31:24];
                    6: next_byte = pl_sys[7:0];
                    7: next_byte = pl_sys[15:8];
                    8: next_byte = pl_sys[23:16];
                    9: next_byte = pl_sys[31:24];
                    10: next_byte = pl_evseq[7:0];
                    11: next_byte = pl_evseq[15:8];
                    12: next_byte = pl_evseq[23:16];
                    13: next_byte = pl_evseq[31:24];
                    default: next_byte = 8'h00;
                endcase
                if (cur_type == TYPE_TIME_STATUS) begin
                    case (idx)
                        0: next_byte = pl_game[7:0];
                        1: next_byte = pl_game[15:8];
                        2: next_byte = pl_game[23:16];
                        3: next_byte = pl_game[31:24];
                        4: next_byte = pl_sys[7:0];
                        5: next_byte = pl_sys[15:8];
                        6: next_byte = pl_sys[23:16];
                        7: next_byte = pl_sys[31:24];
                        default: next_byte = 8'h00;
                    endcase
                end
                if (cur_type != TYPE_PONG && cur_type != TYPE_INPUT_EVENT && cur_type != TYPE_TIME_STATUS)
                    next_byte = 8'h00;
                next_valid = 1'b1;
            end
            S_CRC0: begin next_byte = 8'h00; next_valid = 1'b0; end  // 等待 crc_out 更新
            S_CRC1: begin next_byte = crc_out[7:0]; next_valid = 1'b1; end
            S_CRC2: begin next_byte = crc_out[15:8]; next_valid = 1'b1; end
            default: next_valid = 1'b0;
        endcase
    end

    always @(posedge clk) begin
        if (rst) begin
            state <= S_IDLE;
            tx_push <= 1'b0;
            tx_byte <= 0;
            crc_init <= 1'b1;
            crc_valid <= 1'b0;
        end else begin
            tx_push <= 1'b0;
            crc_valid <= 1'b0;
            crc_init <= 1'b0;

            case (state)
                S_IDLE: begin
                    if (send_input_event) begin
                        pl_key <= ev_key; pl_type <= ev_type;
                        pl_game <= ev_game_tick; pl_sys <= ev_system_tick; pl_evseq <= ev_seq;
                        pl_seq <= pkt_sequence;
                        cur_type <= TYPE_INPUT_EVENT; cur_len <= 8'd14;
                        idx <= 0; seq_i <= 0;
                        crc_init <= 1'b1;
                        state <= S_PAD;
                    end else if (send_pong) begin
                        cur_type <= TYPE_PONG; cur_len <= 8'd0;
                        pl_seq <= pkt_sequence;
                        seq_i <= 0;
                        crc_init <= 1'b1;
                        state <= S_PAD;
                    end else if (send_time_status) begin
                        cur_type <= TYPE_TIME_STATUS; cur_len <= 8'd8;
                        pl_game <= status_game_tick; pl_sys <= status_system_tick;
                        pl_seq <= pkt_sequence;
                        idx <= 0; seq_i <= 0;
                        crc_init <= 1'b1;
                        state <= S_PAD;
                    end
                end
                default: begin
                    if (state == S_CRC0) begin
                        // 等待 crc_out 更新（1 周期），不输出
                        state <= S_CRC1;
                    end else if (next_valid && !tx_full) begin
                        tx_byte <= next_byte;
                        tx_push <= 1'b1;
                        // CRC 覆盖 VERSION..PAYLOAD（MAGIC 不纳入）
                        if (state == S_VER || state == S_TYPE || state == S_FLAGS ||
                            state == S_LEN0 || state == S_LEN1 || state == S_SEQ || state == S_PAYLOAD) begin
                            crc_valid <= 1'b1;
                            crc_byte <= next_byte;
                        end
                        // 状态推进
                        case (state)
                            S_PAD:    state <= S_MAGIC0;
                            S_MAGIC0: state <= S_MAGIC1;
                            S_MAGIC1: state <= S_VER;
                            S_VER:    state <= S_TYPE;
                            S_TYPE:   state <= S_FLAGS;
                            S_FLAGS:  state <= S_LEN0;
                            S_LEN0:   state <= S_LEN1;
                            S_LEN1:   state <= S_SEQ;
                            S_SEQ: begin
                                if (seq_i == 2'd3) begin
                                    seq_i <= 0;
                                    if (cur_len == 0) state <= S_CRC0;
                                    else begin idx <= 0; state <= S_PAYLOAD; end
                                end else seq_i <= seq_i + 1'b1;
                            end
                            S_PAYLOAD: begin
                                if (idx == cur_len - 1) state <= S_CRC0;
                                else idx <= idx + 1'b1;
                            end
                            S_CRC1: state <= S_CRC2;
                            S_CRC2: state <= S_IDLE;
                            default: state <= S_IDLE;
                        endcase
                    end
                end
            endcase
        end
    end
endmodule
