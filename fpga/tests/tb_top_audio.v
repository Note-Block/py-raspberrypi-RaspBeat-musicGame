// tb_top_audio: 顶层仿真——START_GAME + AUDIO_NOTE 后，蜂鸣器 Voice1 应输出方波。
`timescale 1ns / 1ps
module tb_top_audio;

    reg clk100 = 0;
    reg [4:0] keys_in = 5'b0;
    reg spi_sclk = 0;
    reg spi_mosi = 0;
    reg spi_cs = 1;
    wire spi_miso;
    wire [7:0] buzzers;
    wire [4:0] leds;

    top u_top(.clk100(clk100), .keys_in(keys_in),
              .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_miso(spi_miso),
              .spi_cs(spi_cs), .buzzers(buzzers), .leds(leds));

    always #5 clk100 = ~clk100;  // 100MHz

    task send_byte;
        input [7:0] data;
        integer i;
        begin
            for (i = 0; i < 8; i = i + 1) begin
                spi_mosi = data[7 - i];
                #250; spi_sclk = 1;
                #250; spi_sclk = 0;
            end
        end
    endtask

    // 发送一个完整包
    task send_pkt;
        input [7:0] b0, b1, b2, b3, b4, b5, b6, b7, b8, b9, b10, b11, b12;
        begin
            spi_cs = 0;
            #1000;
            send_byte(b0); send_byte(b1); send_byte(b2); send_byte(b3);
            send_byte(b4); send_byte(b5); send_byte(b6); send_byte(b7);
            send_byte(b8); send_byte(b9); send_byte(b10); send_byte(b11);
            send_byte(b12);
            spi_cs = 1;
            #1000;
        end
    endtask

    // 监控 pkt_valid 脉冲和 game 状态
    always @(posedge clk100) begin
        if (u_top.pkt_valid)
            $display("%0t: pkt_valid=1 pkt_type=%h seq=%0d", $time, u_top.pkt_type, u_top.pkt_sequence);
        if (u_top.parser_error_valid)
            $display("%0t: parser_error code=%0d", $time, u_top.parser_error);
    end

    // 监控 parser 状态和输入
    reg [3:0] prev_state;
    initial prev_state = 4'hF;
    always @(posedge clk100) begin
        if (u_top.u_parser.state != prev_state) begin
            $display("%0t: parser state=%0d rx_valid_q=%b rx_dout=%h", $time, u_top.u_parser.state, u_top.rx_valid_q, u_top.rx_dout);
            prev_state = u_top.u_parser.state;
        end
    end

    // 监控音频链
    reg [8:0] prev_af_wr;
    initial prev_af_wr = 9'h1FF;
    always @(posedge clk100) begin
        if (u_top.u_af.wr_ptr != prev_af_wr) begin
            $display("%0t: af wr_ptr=%0d rd_ptr=%0d empty=%b target=%0d voice=%0d note=%0d dur=%0d",
                     $time, u_top.u_af.wr_ptr, u_top.u_af.rd_ptr, u_top.u_af.empty,
                     u_top.u_af.o_target_tick, u_top.u_af.o_voice_id,
                     u_top.u_af.o_midi_note, u_top.u_af.o_duration_tick);
            prev_af_wr = u_top.u_af.wr_ptr;
        end
        if (u_top.u_sched.start_pulse)
            $display("%0t: sched start_pulse id=%0d note=%0d game_tick=%0d",
                     $time, u_top.u_sched.start_id, u_top.u_sched.start_note, u_top.game_tick);
        if (u_top.u_sched.fifo_pop)
            $display("%0t: sched fifo_pop game_tick=%0d", $time, u_top.game_tick);
    end

    integer toggle_count;
    initial begin
        toggle_count = 0;
        #20000;  // 等复位释放

        // START_GAME: 52 50 01 07 00 00 00 01 00 00 00 FD 42
        send_pkt(8'h52, 8'h50, 8'h01, 8'h07, 8'h00, 8'h00, 8'h00, 8'h01, 8'h00, 8'h00, 8'h00, 8'hFD, 8'h42);
        $display("START_GAME sent");
        #1000000;  // 1ms 后看 game_tick 是否启动
        $display("after 1ms: game_tick=%0d running=%b pkt_valid=%b pkt_type=%h",
                 u_top.game_tick, u_top.game_running, u_top.pkt_valid, u_top.pkt_type);

        // AUDIO_NOTE: 52 50 01 0B 00 0A 00 02 00 00 00 E8 03 00 00 00 45 B8 0B 00 00 BD 45 (23 字节)
        spi_cs = 0;
        #1000;
        send_byte(8'h52); send_byte(8'h50); send_byte(8'h01); send_byte(8'h0B);
        send_byte(8'h00); send_byte(8'h0A); send_byte(8'h00); send_byte(8'h02);
        send_byte(8'h00); send_byte(8'h00); send_byte(8'h00); send_byte(8'hE8);
        send_byte(8'h03); send_byte(8'h00); send_byte(8'h00); send_byte(8'h00);
        send_byte(8'h45); send_byte(8'hB8); send_byte(8'h0B); send_byte(8'h00);
        send_byte(8'h00); send_byte(8'hBD); send_byte(8'h45);
        spi_cs = 1;
        #1000;
        $display("AUDIO_NOTE sent");

        // 等 game_tick 推进到 1000（100ms）
        #110000000;  // 110ms

        $display("buzzers = %b, toggle_count = %0d", buzzers, toggle_count);
        $display("game_tick = %0d, running = %b", u_top.game_tick, u_top.game_running);
        if ((toggle_count > 0) && u_top.game_running)
            $display("PASS  (Voice1 已起振，toggle=%0d)", toggle_count);
        else
            $display("FAILED: 无方波输出或计时器未运行 (toggle=%0d running=%b)",
                     toggle_count, u_top.game_running);
        $finish;
    end

    // 统计 buzzer0 的翻转次数（方波输出）
    reg prev_b0;
    initial prev_b0 = 0;
    always @(posedge clk100) begin
        if (buzzers[0] != prev_b0) begin
            toggle_count = toggle_count + 1;
            prev_b0 = buzzers[0];
        end
    end

endmodule
