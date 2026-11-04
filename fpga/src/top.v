
`timescale 1ns / 1ps
module top(
    input  wire        clk100,     // W5
    input  wire [4:0]  keys_in,    // K1~K5（JB1/2/3/4/7）
    input  wire        spi_sclk,   // JC1
    input  wire        spi_mosi,   // JC2
    output wire        spi_miso,   // JC3
    input  wire        spi_cs,     // JC4
    output wire [7:0]  buzzers,    // JA1/2/3/4/7/8/9/10 -> Voice1~8
    output wire [4:0]  leds        // LED15~LED11 -> K1~K5 按下指示
);
    wire clk;
    // 上电复位：配置后约 10us（1024 个 clk100 周期）内 rst=1
    reg [9:0] rst_cnt = 10'd1023;
    wire rst = (rst_cnt != 0);
    always @(posedge clk100) begin
        if (rst_cnt != 0) rst_cnt <= rst_cnt - 1'b1;
    end

    clock_gen u_clk(.clk100(clk100), .rst(rst), .clk(clk));

    // ---- 时间 ----
    wire [31:0] system_tick;
    wire tick_pulse;
    system_timer u_sys(.clk(clk), .rst(rst), .system_tick(system_tick), .tick_pulse(tick_pulse));

    wire [31:0] game_tick;
    wire game_running;
    reg  game_start, game_pause, game_resume, game_stop;
    game_timer u_game(.clk(clk), .rst(rst), .tick_pulse(tick_pulse),
                      .start(game_start), .pause(game_pause), .resume(game_resume),
                      .stop(game_stop), .game_tick(game_tick), .running(game_running));

    // ---- SPI ----
    wire rx_push, rx_full;
    wire [7:0] rx_byte;
    wire rx_pop;
    wire rx_empty;
    wire [7:0] rx_dout;
    wire tx_push, tx_full;
    wire [7:0] tx_byte;
    wire tx_pop;
    wire tx_empty;
    wire [7:0] tx_dout;

    // parser 状态诊断字节：tx_fifo 空时 spi_slave 输出此字节
    reg [7:0] parser_diag;
    wire [4:0] key_sync, key_stable;
    wire [4:0] key_down, key_up;

    // LED 按键指示：K1~K5 按下（消抖后高电平）时对应 LED15~LED11 点亮
    assign leds = key_stable;

    spi_slave u_spi(.clk(clk), .rst(rst), .sclk(spi_sclk), .mosi(spi_mosi), .cs(spi_cs),
                    .miso(spi_miso), .rx_push(rx_push), .rx_byte(rx_byte),
                    .tx_pop(tx_pop), .tx_empty(tx_empty), .tx_byte(tx_dout),
                    .diag_byte(parser_diag));

    rx_fifo u_rxf(.clk(clk), .rst(rst), .push(rx_push), .din(rx_byte),
                  .pop(rx_pop), .dout(rx_dout), .empty(rx_empty), .full(rx_full));
    tx_fifo u_txf(.clk(clk), .rst(rst), .push(tx_push), .din(tx_byte),
                  .pop(tx_pop), .dout(tx_dout), .empty(tx_empty), .full(tx_full));

    // rx_fifo 首字节流水：pop 后下一周期 dout 有效；parser 用 rx_valid_q 收字节
    assign rx_pop = !rx_empty;
    reg rx_valid_q;
    always @(posedge clk) begin
        if (rst) rx_valid_q <= 1'b0;
        else rx_valid_q <= rx_pop;
    end

    // ---- 协议 ----
    wire pkt_valid;
    wire [7:0] pkt_type;
    wire [7:0] pkt_flags;
    wire [31:0] pkt_sequence;
    wire payload_valid;
    wire [7:0] payload_byte;
    wire [7:0] parser_error;
    wire parser_error_valid;

    packet_parser u_parser(.clk(clk), .rst(rst), .rx_byte(rx_dout), .rx_valid(rx_valid_q),
                           .pkt_valid(pkt_valid), .pkt_type(pkt_type), .pkt_flags(pkt_flags),
                           .pkt_sequence(pkt_sequence), .payload_valid(payload_valid),
                           .payload_byte(payload_byte), .error_code(parser_error),
                           .error_valid(parser_error_valid));

    // parser 诊断字节：idle=0xAA，收到有效包=0x50，错误=0xE0|code
    always @(posedge clk) begin
        if (rst) parser_diag <= 8'hAA;               // idle
        else if (parser_error_valid) parser_diag <= 8'hE0 | parser_error;  // 错误
        else if (pkt_valid) parser_diag <= 8'h50;    // 收到有效包
        else parser_diag <= 8'hAA;                   // idle
    end

    // AUDIO_NOTE payload 捕获（10 字节）
    reg [79:0] audio_buf;
    reg [3:0]  audio_cnt;
    wire audio_note_ready = pkt_valid && (pkt_type == 8'h0B);  // AUDIO_NOTE

    always @(posedge clk) begin
        if (rst) begin
            audio_buf <= 0; audio_cnt <= 0;
        end else begin
            if (payload_valid) begin
                audio_buf <= {audio_buf[71:0], payload_byte};
                audio_cnt <= audio_cnt + 1'b1;
            end
            if (pkt_valid) audio_cnt <= 0;
        end
    end

    // ---- 输入采集 ----
    genvar ki;
    generate
        for (ki = 0; ki < 5; ki = ki + 1) begin : gen_key
            input_sync u_sync(.clk(clk), .d(keys_in[ki]), .q(key_sync[ki]));
            debounce u_deb(.clk(clk), .rst(rst), .tick_pulse(tick_pulse), .in(key_sync[ki]), .out(key_stable[ki]));
            edge_detector u_edge(.clk(clk), .rst(rst), .in(key_stable[ki]), .down(key_down[ki]), .up(key_up[ki]));
        end
    endgenerate

    // 输入事件 -> input_event_fifo
    reg  [31:0] input_seq;
    reg         ififo_push;
    reg  [2:0]  ififo_key;
    reg  [1:0]  ififo_type;
    wire [2:0]  o_key; wire [1:0] o_type;
    wire [31:0] o_game, o_sys, o_seq;
    wire ififo_empty, ififo_full, ififo_overflow;
    reg         ififo_pop;

    input_event_fifo u_ievf(.clk(clk), .rst(rst), .push(ififo_push),
        .key_id(ififo_key), .ev_type(ififo_type), .game_tick(game_tick),
        .system_tick(system_tick), .sequence(input_seq),
        .pop(ififo_pop), .o_key_id(o_key), .o_type(o_type),
        .o_game_tick(o_game), .o_system_tick(o_sys), .o_sequence(o_seq),
        .empty(ififo_empty), .full(ififo_full), .overflow(ififo_overflow));

    integer k;
    always @(posedge clk) begin
        if (rst) begin
            input_seq <= 0; ififo_push <= 0;
        end else begin
            ififo_push <= 1'b0;
            for (k = 0; k < 5; k = k + 1) begin
                if (key_down[k] || key_up[k]) begin
                    ififo_push <= 1'b1;
                    ififo_key  <= k[2:0] + 3'd1;                 // K1=1..K5=5
                    ififo_type <= key_down[k] ? 2'd1 : 2'd2;    // DOWN=1 UP=2
                    input_seq  <= input_seq + 1'b1;
                end
            end
        end
    end

    // ---- 音频 ----
    wire af_push, af_pop, af_empty;
    wire [31:0] af_target; wire [2:0] af_voice; wire [6:0] af_note; wire [31:0] af_dur;
    reg af_clear;
    // audio_buf 填充方向为"首字节最高位"，故 target/duration 需反转字节序成小端
    audio_event_fifo u_af(.clk(clk), .rst(rst), .push(af_push),
        .target_tick({audio_buf[55:48], audio_buf[63:56], audio_buf[71:64], audio_buf[79:72]}),
        .voice_id(audio_buf[42:40]),
        .midi_note(audio_buf[38:32]),
        .duration_tick({audio_buf[7:0], audio_buf[15:8], audio_buf[23:16], audio_buf[31:24]}),
        .pop(af_pop), .clear(af_clear), .o_target_tick(af_target), .o_voice_id(af_voice),
        .o_midi_note(af_note), .o_duration_tick(af_dur), .empty(af_empty), .full());

    wire sch_start, sch_stop, sch_stop_all;
    wire [2:0] sch_start_id, sch_stop_id;
    wire [6:0] sch_start_note;
    audio_scheduler u_sched(.clk(clk), .rst(rst), .game_tick(game_tick),
        .fifo_empty(af_empty), .ev_target(af_target), .ev_voice(af_voice),
        .ev_note(af_note), .ev_dur(af_dur), .fifo_pop(af_pop),
        .start_pulse(sch_start), .start_id(sch_start_id), .start_note(sch_start_note),
        .stop_pulse(sch_stop), .stop_id(sch_stop_id), .stop_all(sch_stop_all),
        .ctrl_stop_all(game_stop || af_clear), .ctrl_pause(game_pause),
        .ctrl_resume(game_resume), .ctrl_start(game_start));

    voice_bank u_vb(.clk(clk), .rst(rst), .start_pulse(sch_start), .start_id(sch_start_id),
        .start_note(sch_start_note), .stop_pulse(sch_stop), .stop_id(sch_stop_id),
        .stop_all(sch_stop_all), .out(buzzers));

    // ---- 命令执行 ----
    reg [31:0] out_seq;
    reg b_pong, b_input_event, b_time_status;
    reg b_pong_pending, b_time_status_pending;
    reg [10:0] resp_delay;
    reg [31:0] b_ev_seq; reg [2:0] b_ev_key; reg [1:0] b_ev_type;
    reg [31:0] b_ev_game, b_ev_sys;
    reg [31:0] b_status_game, b_status_sys;
    reg cs_s1, cs_high;
    wire builder_busy;

    // CS 高电平同步（用于延迟响应生成，避免在命令传输末尾被提前消费）
    always @(posedge clk) begin
        if (rst) begin
            cs_s1 <= 1'b1; cs_high <= 1'b1;
        end else begin
            cs_s1 <= spi_cs;
            cs_high <= cs_s1;
        end
    end

    always @(posedge clk) begin
        if (rst) begin
            game_start <= 0; game_pause <= 0; game_resume <= 0; game_stop <= 0; af_clear <= 0;
            b_pong <= 0; b_input_event <= 0; b_time_status <= 0; out_seq <= 0;
            b_pong_pending <= 0; b_time_status_pending <= 0; resp_delay <= 0;
        end else begin
            game_start <= 0; game_pause <= 0; game_resume <= 0; game_stop <= 0; af_clear <= 0;
            b_pong <= 0; b_time_status <= 0;
            // 注意：b_input_event 采用 pending 语义（在下方由 builder 忙时清除），
            // 不在每周期开头清零，避免 builder 忙碌期间丢失输入事件脉冲。

            if (pkt_valid) begin
                case (pkt_type)
                    8'h01: begin b_pong_pending <= 1; end                    // PING
                    8'h03: begin b_time_status_pending <= 1; b_status_game <= game_tick; b_status_sys <= system_tick; end // SYNC_REQ
                    8'h05: begin game_start <= 0; game_stop <= 1; end      // RESET
                    8'h06: begin game_stop <= 1; end                       // PREPARE_GAME
                    8'h07: begin game_start <= 1; end                      // START_GAME
                    8'h08: begin game_pause <= 1; end                      // PAUSE_GAME
                    8'h09: begin game_resume <= 1; end                     // RESUME_GAME
                    8'h0A: begin game_stop <= 1; end                       // STOP_GAME
                    8'h0C: begin af_clear <= 1; end                        // AUDIO_CLEAR：清事件队列+停全部 Voice
                    8'h0F: begin b_time_status_pending <= 1; b_status_game <= game_tick; b_status_sys <= system_tick; end // TIME_REQ
                    default: ;
                endcase
            end

            // CS 拉高后延迟 2048 周期再触发响应，确保 SCLK 完全停止（避免响应被提前 pop）。
            // 仅当 builder 空闲时才生成 PONG/TIME_STATUS，否则保持 pending 等待。
            if (b_pong_pending || b_time_status_pending) begin
                if (cs_high) begin
                    if (resp_delay == 11'd2047 && !builder_busy) begin
                        if (b_pong_pending) begin
                            b_pong <= 1;
                            b_pong_pending <= 0;
                        end
                        if (b_time_status_pending) begin
                            b_time_status <= 1;
                            b_time_status_pending <= 0;
                        end
                        resp_delay <= 0;
                    end else if (resp_delay != 11'd2047) begin
                        resp_delay <= resp_delay + 1'b1;
                    end
                end else begin
                    resp_delay <= 0;
                end
            end else begin
                resp_delay <= 0;
            end

            // 输入事件 -> builder。
            // 仅当无 PONG/TIME_STATUS 待处理、且 builder 空闲时触发；
            // b_input_event 保持 1 直到 builder 进入忙态（下方清除），防止脉冲丢失。
            if (!b_input_event && !builder_busy && !ififo_empty &&
                !b_pong && !b_time_status && !b_pong_pending && !b_time_status_pending) begin
                ififo_pop <= 1;
                b_input_event <= 1;
                b_ev_key <= o_key; b_ev_type <= o_type;
                b_ev_game <= o_game; b_ev_sys <= o_sys; b_ev_seq <= o_seq;
                out_seq <= out_seq + 1'b1;
            end else begin
                ififo_pop <= 0;
            end

            // builder 已捕捉 input_event（从 IDLE 进入忙态），清除 pending
            if (b_input_event && builder_busy) begin
                b_input_event <= 0;
            end
        end
    end

    packet_builder u_builder(.clk(clk), .rst(rst),
        .send_pong(b_pong), .send_input_event(b_input_event),
        .ev_key(b_ev_key), .ev_type(b_ev_type), .ev_game_tick(b_ev_game),
        .ev_system_tick(b_ev_sys), .ev_seq(b_ev_seq),
        .send_time_status(b_time_status), .status_game_tick(b_status_game),
        .status_system_tick(b_status_sys), .pkt_sequence(out_seq),
        .tx_push(tx_push), .tx_byte(tx_byte), .tx_full(tx_full),
        .busy(builder_busy));

    // AUDIO_NOTE 入队；AUDIO_CLEAR 已在上方命令执行区实现（af_clear -> 清 FIFO + 停声）
    assign af_push = audio_note_ready;

endmodule
