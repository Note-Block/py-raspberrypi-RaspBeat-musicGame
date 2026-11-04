// tb_top_pause: 顶层仿真——暂停时蜂鸣器静音，恢复后下一音符继续发声。
// 步骤：START_GAME -> AUDIO_NOTE(长音) -> 等待发声 -> PAUSE_GAME
//       -> 断言 buzzers==0 且不再翻转 -> RESUME_GAME -> 新 AUDIO_NOTE -> 再次翻转
`timescale 1ns / 1ps
module tb_top_pause;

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

    // ---- 包头相同、只有 TYPE/SEQ/CRC 不同的 13 字节命令 ----
    task send_cmd13;
        input [7:0] t, s3, s2, s1, s0, c1, c0;
        begin
            spi_cs = 0;
            #1000;
            send_byte(8'h52); send_byte(8'h50); send_byte(8'h01); send_byte(t);
            send_byte(8'h00); send_byte(8'h00); send_byte(8'h00);
            send_byte(s3); send_byte(s2); send_byte(s1); send_byte(s0);
            send_byte(c1); send_byte(c0);
            spi_cs = 1;
            #1000;
        end
    endtask

    // AUDIO_NOTE 23 字节（CRC 由 Python 协议层预生成）
    // NOTE1: target=1000 tick(100ms) voice=0 note=69 dur=60000
    task send_note1;
        begin
            spi_cs = 0;
            #1000;
            send_byte(8'h52); send_byte(8'h50); send_byte(8'h01); send_byte(8'h0B);
            send_byte(8'h00); send_byte(8'h0A); send_byte(8'h00);
            send_byte(8'h04); send_byte(8'h00); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'hE8); send_byte(8'h03); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'h00); send_byte(8'h45);
            send_byte(8'h60); send_byte(8'hEA); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'h1B); send_byte(8'hF4);
            spi_cs = 1;
            #1000;
        end
    endtask

    // NOTE2: target=0（立即到期）voice=1 note=72 dur=30000
    task send_note2;
        begin
            spi_cs = 0;
            #1000;
            send_byte(8'h52); send_byte(8'h50); send_byte(8'h01); send_byte(8'h0B);
            send_byte(8'h00); send_byte(8'h0A); send_byte(8'h00);
            send_byte(8'h05); send_byte(8'h00); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'h00); send_byte(8'h00); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'h01); send_byte(8'h48);
            send_byte(8'h30); send_byte(8'h75); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'hBF); send_byte(8'h02);
            spi_cs = 1;
            #1000;
        end
    endtask

    // NOTE3: target=0（立即到期）voice=2 note=76 dur=30000（REPLAY 场景）
    task send_note3;
        begin
            spi_cs = 0;
            #1000;
            send_byte(8'h52); send_byte(8'h50); send_byte(8'h01); send_byte(8'h0B);
            send_byte(8'h00); send_byte(8'h0A); send_byte(8'h00);
            send_byte(8'h08); send_byte(8'h00); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'h00); send_byte(8'h00); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'h02); send_byte(8'h4C);
            send_byte(8'h30); send_byte(8'h75); send_byte(8'h00); send_byte(8'h00);
            send_byte(8'hF6); send_byte(8'h28);
            spi_cs = 1;
            #1000;
        end
    endtask

    integer toggles;
    integer toggles1;
    integer toggles2;
    reg prev_b0;
    reg prev_b1;
    reg prev_b2;
    integer errors;

    initial begin
        toggles = 0; toggles1 = 0; toggles2 = 0;
        errors = 0; prev_b0 = 0; prev_b1 = 0; prev_b2 = 0;
        #20000;

        // 1) START_GAME
        send_cmd13(8'h07, 8'h01, 8'h00, 8'h00, 8'h00, 8'hFD, 8'h42);
        #1000000;

        // 2) 长音：target=1000(100ms) voice=0 note=69 dur=60000(6s)
        send_note1();

        // 3) 等 game_tick 过 1000 -> 应该开始响
        #110000000;   // 110ms
        $display("after note: buzzers=%b toggles=%0d game_tick=%0d", buzzers, toggles, u_top.game_tick);
        if (toggles == 0) begin $display("FAIL: buzzer not sounding before pause"); errors = errors + 1; end

        // 4) PAUSE_GAME -> 应立即静音
        send_cmd13(8'h08, 8'h02, 8'h00, 8'h00, 8'h00, 8'hE3, 8'h00);
        #500000;      // 0.5ms 让 stop_all 生效
        $display("after pause: buzzers=%b", buzzers);
        if (buzzers != 8'b0) begin $display("FAIL: buzzer still sounding after pause"); errors = errors + 1; end

        // 5) 暂停期间长时间等待（game_tick 冻结）：不得再发声
        toggles = 0;
        #50000000;    // 50ms
        $display("during pause (50ms): buzzers=%b toggles=%0d game_tick=%0d",
                 buzzers, toggles, u_top.game_tick);
        if (buzzers != 8'b0 || toggles != 0) begin
            $display("FAIL: buzzer active during pause"); errors = errors + 1;
        end

        // 6) RESUME_GAME + 新音符（target=0 => 立即到期，voice 1）
        send_cmd13(8'h09, 8'h03, 8'h00, 8'h00, 8'h00, 8'h84, 8'h31);
        send_note2();
        toggles1 = 0;
        #100000000;   // 100ms：足够看到多次方波翻转
        $display("after resume: buzzers=%b voice1_toggles=%0d game_tick=%0d",
                 buzzers, toggles1, u_top.game_tick);
        if (toggles1 == 0) begin $display("FAIL: buzzer not resumed after pause"); errors = errors + 1; end

        // 7) REPLAY 场景：PAUSE -> PREPARE_GAME -> START_GAME -> 新音符，必须能发声
        //    （REPLAY 不会发 RESUME_GAME，暂停状态必须由 PREPARE/START 解除）
        send_cmd13(8'h08, 8'h04, 8'h00, 8'h00, 8'h00, 8'h7A, 8'h27);   // PAUSE (seq 4)
        #200000;
        send_cmd13(8'h06, 8'h06, 8'h00, 8'h00, 8'h00, 8'h03, 8'h54);   // PREPARE_GAME
        send_cmd13(8'h07, 8'h07, 8'h00, 8'h00, 8'h00, 8'h64, 8'h65);   // START_GAME
        send_note3();
        toggles2 = 0;
        #100000000;   // 100ms
        $display("after replay: buzzers=%b voice2_toggles=%0d game_tick=%0d",
                 buzzers, toggles2, u_top.game_tick);
        if (toggles2 == 0) begin $display("FAIL: no sound after replay (pause state stuck)"); errors = errors + 1; end

        if (errors == 0) $display("PASS");
        else             $display("FAILED: %0d error(s)", errors);
        $finish;
    end

    // 统计 buzzer 翻转次数（方波输出）
    always @(posedge clk100) begin
        if (buzzers[0] != prev_b0) begin
            toggles = toggles + 1;
            prev_b0 = buzzers[0];
        end
        if (buzzers[1] != prev_b1) begin
            toggles1 = toggles1 + 1;
            prev_b1 = buzzers[1];
        end
        if (buzzers[2] != prev_b2) begin
            toggles2 = toggles2 + 1;
            prev_b2 = buzzers[2];
        end
    end

endmodule
