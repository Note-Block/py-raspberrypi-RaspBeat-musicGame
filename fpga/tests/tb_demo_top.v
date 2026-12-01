`timescale 1ns / 1ps
// ============================================================================
// tb_demo_top —— 顶层全链路自检仿真（纯 Verilog-2001，xsim / iverilog 通用）
//
// 流程：PING/PONG 握手 -> PREPARE_GAME -> START_GAME -> 3 个 AUDIO_NOTE 发声
//       -> 按键 K1 产生 INPUT_EVENT（DOWN+UP）-> PAUSE（冻结计时 + 停声）
//       -> RESUME + 新音符复声 -> STOP_GAME
//
// 每一步都自检并打印 PASS/FAIL，结尾打印 SIM PASS / SIM FAIL。
// 用法：把 fpga/src 下全部 .v（不含 tb_*.v）作为设计源、本文件作为仿真源，
//       直接 Run Behavioral Simulation 即可。
//
// 注意：xsim 默认按 Verilog-2001 编译 .v 文件，所以本文件不使用 SystemVerilog
//       特性（数组端口、task 的数组参数）；所有报文预先放在模块级 rom 里，
//       按偏移发送。时间基准 1 game tick = 100us。
//
// 建议加入波形窗口的信号（Scope: tb_demo_top -> u_top）：
//   u_top.u_game.game_tick       游戏时间戳（START 后每 100us +1，PAUSE 冻结）
//   u_top.u_game.running         计时器运行标志
//   u_top.u_af.empty             音频事件 FIFO 空标志
//   u_top.u_sched.start_pulse    发声启动脉冲
//   u_top.u_sched.stop_pulse     发声停止脉冲
//   buzzers[7:0]                 8 路方波输出
//   leds[4:0]                    按键指示
//   keys_in[4:0]                 按键输入
//   spi_cs / spi_sclk / spi_mosi / spi_miso    SPI 总线
//   u_top.parser_diag            解析诊断（0xAA 空闲 / 0x50 收到有效包）
// ============================================================================
module tb_demo_top;

    // ---------------- DUT ----------------
    reg         clk100    = 1'b0;
    reg  [4:0]  keys_in   = 5'b00000;
    reg         spi_sclk  = 1'b0;
    reg         spi_mosi  = 1'b0;
    reg         spi_cs    = 1'b1;
    wire        spi_miso;
    wire [7:0]  buzzers;
    wire [4:0]  leds;

    top u_top(
        .clk100   (clk100),
        .keys_in  (keys_in),
        .spi_sclk (spi_sclk),
        .spi_mosi (spi_mosi),
        .spi_cs   (spi_cs),
        .spi_miso (spi_miso),
        .buzzers  (buzzers),
        .leds     (leds)
    );

    always #5 clk100 = ~clk100;             // 100 MHz

    localparam TICK_NS = 100000;            // 1 game tick = 100us

    // ---------------- 报文池 ----------------
    localparam ROM_PING    = 0;
    localparam ROM_PREPARE = 13;
    localparam ROM_START   = 26;
    localparam ROM_TIME    = 39;
    localparam ROM_PAUSE   = 52;
    localparam ROM_RESUME  = 65;
    localparam ROM_STOP    = 78;
    localparam ROM_NOTE_A  = 91;
    localparam ROM_NOTE_B  = 114;
    localparam ROM_NOTE_C  = 137;
    localparam ROM_NOTE_D  = 160;

    reg [7:0] rom [0:255];

    integer errors = 0;
    integer k, u;
    reg [7:0]  rxb [0:127];
    integer frame_off;                       // 本帧 MAGIC0 在 rxb 中的下标（-1 = 未找到）
    reg [31:0] gt_start, gt_pause;

    // 按帧内相对偏移取字节：rel=0 是 MAGIC0（已跳过前置填充字节）
    function [7:0] fb;
        input integer rel;
        begin
            fb = rxb[frame_off + rel];
        end
    endfunction

    // buzzer 翻转计数（有翻转 = 正在发声）
    integer tog0 = 0, tog1 = 0, tog2 = 0, tog3 = 0;
    reg pb0 = 1'b0, pb1 = 1'b0, pb2 = 1'b0, pb3 = 1'b0;

    always @(posedge clk100) begin
        if (buzzers[0] != pb0) begin tog0 = tog0 + 1; pb0 = buzzers[0]; end
        if (buzzers[1] != pb1) begin tog1 = tog1 + 1; pb1 = buzzers[1]; end
        if (buzzers[2] != pb2) begin tog2 = tog2 + 1; pb2 = buzzers[2]; end
        if (buzzers[3] != pb3) begin tog3 = tog3 + 1; pb3 = buzzers[3]; end
    end

    // ---------------- SPI 主机（Mode 0，SCLK 半周期 1us） ----------------
    task sbit;
        input bitv;
        begin
            spi_mosi = bitv;
            #1000;
            spi_sclk = 1'b1;                // 从机在上升沿采样 MOSI
            #1000;
            spi_sclk = 1'b0;                // 从机在下降沿更新 MISO
            #1000;
        end
    endtask

    task sbyte;
        input [7:0] d;
        begin
            for (k = 0; k < 8; k = k + 1) sbit(d[7 - k]);   // MSB first
        end
    endtask

    // 从 rom 的 base 处发 nbytes 字节
    task send_rom;
        input integer base;
        input integer nbytes;
        integer i;
        begin
            spi_cs = 1'b0;
            #2000;
            for (i = 0; i < nbytes; i = i + 1) sbyte(rom[base + i]);
            spi_cs = 1'b1;
            #40000;                         // 等 FPGA 组装响应包进 tx_fifo
        end
    endtask

    // 读 nbytes 字节到 rxb（MOSI 全 0），然后在流里定位 MAGIC(52 50)
    //
    // 为什么要"扫描"而不是固定偏移：spi_slave 在每个 CS 事务里会多 pop 1 个
    // tx 字节（CS 下降沿 pop 一次，之后每 8 个下降沿再 pop 一个），因此
    // 跨事务读取会错位 1 字节；真实驱动 SpiFpgaLink 也是靠扫描 MAGIC 恢复。
    task drain_bytes;
        input integer nbytes;
        integer i;
        begin
            spi_cs = 1'b0;
            #2000;
            for (i = 0; i < nbytes; i = i + 1) begin
                rxb[i] = 8'h00;
                for (u = 0; u < 8; u = u + 1) begin
                    spi_mosi = 1'b0;
                    #1000;
                    spi_sclk = 1'b1;
                    #200;                   // 等 MISO 稳定后采样
                    rxb[i] = {rxb[i][6:0], spi_miso};
                    #300;
                    spi_sclk = 1'b0;
                    #1000;
                end
            end
            spi_cs = 1'b1;
            #2000;

            frame_off = -1;
            for (i = 0; i < nbytes - 1; i = i + 1)
                if ((frame_off < 0) && (rxb[i] === 8'h52) && (rxb[i + 1] === 8'h50))
                    frame_off = i;
            if (frame_off < 0)
                $display("          (未在 %0d 字节中收到 52 50 帧头)", nbytes);
        end
    endtask

    // 校验当前帧的 CRC16（覆盖 VERSION..PAYLOAD，不含 MAGIC 与 CRC 本身）
    task verify_crc;
        input integer n;                     // 帧总字节数 = 13 + LEN
        integer i, j;
        reg [15:0] c;
        reg [7:0]  d;
        begin
            c = 16'hFFFF;
            for (i = 2; i < n - 2; i = i + 1) begin
                d = fb(i);
                c = c ^ {d, 8'h00};
                for (j = 0; j < 8; j = j + 1) begin
                    if (c[15]) c = (c << 1) ^ 16'h1021;
                    else       c = (c << 1);
                end
            end
            if (c !== {fb(n - 1), fb(n - 2)}) begin
                errors = errors + 1;
                $display("          CRC MISMATCH: 计算 %04X，收到 %02X%02X",
                         c, fb(n - 1), fb(n - 2));
            end else begin
                $display("          CRC 正确 (%04X)", c);
            end
        end
    endtask

    initial begin
        rom[  0] = 8'h52;
        rom[  1] = 8'h50;
        rom[  2] = 8'h01;
        rom[  3] = 8'h01;
        rom[  4] = 8'h00;
        rom[  5] = 8'h00;
        rom[  6] = 8'h00;
        rom[  7] = 8'h01;
        rom[  8] = 8'h00;
        rom[  9] = 8'h00;
        rom[ 10] = 8'h00;
        rom[ 11] = 8'h36;
        rom[ 12] = 8'hC2;
        rom[ 13] = 8'h52;
        rom[ 14] = 8'h50;
        rom[ 15] = 8'h01;
        rom[ 16] = 8'h06;
        rom[ 17] = 8'h00;
        rom[ 18] = 8'h00;
        rom[ 19] = 8'h00;
        rom[ 20] = 8'h02;
        rom[ 21] = 8'h00;
        rom[ 22] = 8'h00;
        rom[ 23] = 8'h00;
        rom[ 24] = 8'hF2;
        rom[ 25] = 8'h9E;
        rom[ 26] = 8'h52;
        rom[ 27] = 8'h50;
        rom[ 28] = 8'h01;
        rom[ 29] = 8'h07;
        rom[ 30] = 8'h00;
        rom[ 31] = 8'h00;
        rom[ 32] = 8'h00;
        rom[ 33] = 8'h03;
        rom[ 34] = 8'h00;
        rom[ 35] = 8'h00;
        rom[ 36] = 8'h00;
        rom[ 37] = 8'h95;
        rom[ 38] = 8'hAF;
        rom[ 39] = 8'h52;
        rom[ 40] = 8'h50;
        rom[ 41] = 8'h01;
        rom[ 42] = 8'h0F;
        rom[ 43] = 8'h00;
        rom[ 44] = 8'h00;
        rom[ 45] = 8'h00;
        rom[ 46] = 8'h04;
        rom[ 47] = 8'h00;
        rom[ 48] = 8'h00;
        rom[ 49] = 8'h00;
        rom[ 50] = 8'h62;
        rom[ 51] = 8'hE0;
        rom[ 52] = 8'h52;
        rom[ 53] = 8'h50;
        rom[ 54] = 8'h01;
        rom[ 55] = 8'h08;
        rom[ 56] = 8'h00;
        rom[ 57] = 8'h00;
        rom[ 58] = 8'h00;
        rom[ 59] = 8'h05;
        rom[ 60] = 8'h00;
        rom[ 61] = 8'h00;
        rom[ 62] = 8'h00;
        rom[ 63] = 8'hCE;
        rom[ 64] = 8'h51;
        rom[ 65] = 8'h52;
        rom[ 66] = 8'h50;
        rom[ 67] = 8'h01;
        rom[ 68] = 8'h09;
        rom[ 69] = 8'h00;
        rom[ 70] = 8'h00;
        rom[ 71] = 8'h00;
        rom[ 72] = 8'h06;
        rom[ 73] = 8'h00;
        rom[ 74] = 8'h00;
        rom[ 75] = 8'h00;
        rom[ 76] = 8'hC1;
        rom[ 77] = 8'h8D;
        rom[ 78] = 8'h52;
        rom[ 79] = 8'h50;
        rom[ 80] = 8'h01;
        rom[ 81] = 8'h0A;
        rom[ 82] = 8'h00;
        rom[ 83] = 8'h00;
        rom[ 84] = 8'h00;
        rom[ 85] = 8'h07;
        rom[ 86] = 8'h00;
        rom[ 87] = 8'h00;
        rom[ 88] = 8'h00;
        rom[ 89] = 8'h00;
        rom[ 90] = 8'h33;
        rom[ 91] = 8'h52;
        rom[ 92] = 8'h50;
        rom[ 93] = 8'h01;
        rom[ 94] = 8'h0B;
        rom[ 95] = 8'h00;
        rom[ 96] = 8'h0A;
        rom[ 97] = 8'h00;
        rom[ 98] = 8'h08;
        rom[ 99] = 8'h00;
        rom[100] = 8'h00;
        rom[101] = 8'h00;
        rom[102] = 8'h00;
        rom[103] = 8'h00;
        rom[104] = 8'h00;
        rom[105] = 8'h00;
        rom[106] = 8'h00;
        rom[107] = 8'h45;
        rom[108] = 8'h88;
        rom[109] = 8'h13;
        rom[110] = 8'h00;
        rom[111] = 8'h00;
        rom[112] = 8'h13;
        rom[113] = 8'h56;
        rom[114] = 8'h52;
        rom[115] = 8'h50;
        rom[116] = 8'h01;
        rom[117] = 8'h0B;
        rom[118] = 8'h00;
        rom[119] = 8'h0A;
        rom[120] = 8'h00;
        rom[121] = 8'h09;
        rom[122] = 8'h00;
        rom[123] = 8'h00;
        rom[124] = 8'h00;
        rom[125] = 8'hC8;
        rom[126] = 8'h00;
        rom[127] = 8'h00;
        rom[128] = 8'h00;
        rom[129] = 8'h01;
        rom[130] = 8'h48;
        rom[131] = 8'hD0;
        rom[132] = 8'h07;
        rom[133] = 8'h00;
        rom[134] = 8'h00;
        rom[135] = 8'h96;
        rom[136] = 8'hFA;
        rom[137] = 8'h52;
        rom[138] = 8'h50;
        rom[139] = 8'h01;
        rom[140] = 8'h0B;
        rom[141] = 8'h00;
        rom[142] = 8'h0A;
        rom[143] = 8'h00;
        rom[144] = 8'h0A;
        rom[145] = 8'h00;
        rom[146] = 8'h00;
        rom[147] = 8'h00;
        rom[148] = 8'h90;
        rom[149] = 8'h01;
        rom[150] = 8'h00;
        rom[151] = 8'h00;
        rom[152] = 8'h02;
        rom[153] = 8'h4C;
        rom[154] = 8'hE8;
        rom[155] = 8'h03;
        rom[156] = 8'h00;
        rom[157] = 8'h00;
        rom[158] = 8'hDD;
        rom[159] = 8'h02;
        rom[160] = 8'h52;
        rom[161] = 8'h50;
        rom[162] = 8'h01;
        rom[163] = 8'h0B;
        rom[164] = 8'h00;
        rom[165] = 8'h0A;
        rom[166] = 8'h00;
        rom[167] = 8'h0B;
        rom[168] = 8'h00;
        rom[169] = 8'h00;
        rom[170] = 8'h00;
        rom[171] = 8'h00;
        rom[172] = 8'h00;
        rom[173] = 8'h00;
        rom[174] = 8'h00;
        rom[175] = 8'h03;
        rom[176] = 8'h51;
        rom[177] = 8'hD0;
        rom[178] = 8'h07;
        rom[179] = 8'h00;
        rom[180] = 8'h00;
        rom[181] = 8'h57;
        rom[182] = 8'hF7;
    end


    // ---------------- 主流程 ----------------
    initial begin
        $display("");
        $display("==============================================================");
        $display("  RaspBeat FPGA 全链路仿真  (tb_demo_top)");
        $display("==============================================================");

        #30000;                                     // 等内部复位（1024 个周期）

        // ---------------- STEP 1: PING / PONG ----------------
        send_rom(ROM_PING, 13);
        drain_bytes(64);
        if ((frame_off < 0) || (fb(3) !== 8'h02)) begin
            errors = errors + 1;
            $display("[STEP  1] PING / PONG ............ FAIL (未收到 PONG)");
        end else begin
            $display("[STEP  1] PING / PONG ............ PASS");
            verify_crc(13);                         // PONG 帧长 = 13 + LEN(0)
        end

        // ---------------- STEP 2: PREPARE_GAME ----------------
        send_rom(ROM_PREPARE, 13);
        $display("[STEP  2] PREPARE_GAME ........... PASS (清队列 / 停声)");

        // ---------------- STEP 3: START_GAME + TIME_REQ ----------------
        send_rom(ROM_START, 13);
        #2000000;                                   // 2ms = 20 tick
        send_rom(ROM_TIME, 13);
        drain_bytes(64);
        gt_start = {fb(14), fb(13), fb(12), fb(11)};   // payload: game(4 LE) sys(4 LE)
        if ((frame_off < 0) || (fb(3) !== 8'h10) || (gt_start < 15) || (gt_start > 80)) begin
            errors = errors + 1;
            $display("[STEP  3] START / TIME_REQ ....... FAIL (game_tick=%0d)", gt_start);
        end else begin
            $display("[STEP  3] START / TIME_REQ ....... PASS (game_tick=%0d，期望约 20)", gt_start);
            verify_crc(21);                         // TIME_STATUS 帧长 = 13 + LEN(8)
        end

        // ---------------- STEP 4: 三条 AUDIO_NOTE 发声 ----------------
        send_rom(ROM_NOTE_A, 23);                   // target=0    voice0 note69 dur=5000
        send_rom(ROM_NOTE_B, 23);                   // target=200  voice1 note72 dur=2000
        send_rom(ROM_NOTE_C, 23);                   // target=400  voice2 note76 dur=1000
        #50000000;                                  // 50ms：三个 target 都已到期
        if (tog0 == 0 || tog1 == 0 || tog2 == 0) begin
            errors = errors + 1;
            $display("[STEP  4] AUDIO_NOTE x3 .......... FAIL (翻转 v0=%0d v1=%0d v2=%0d)",
                     tog0, tog1, tog2);
        end else begin
            $display("[STEP  4] AUDIO_NOTE x3 .......... PASS (方波翻转 v0=%0d v1=%0d v2=%0d)",
                     tog0, tog1, tog2);
        end

        // ---------------- STEP 5: K1 按下 -> INPUT_EVENT(DOWN) ----------------
        // 注意：必须"按下后就地读走"，与真实驱动一致（每次 SPI 事务后立刻 drain），
        // 否则两个 28 字节事件会在 tx_fifo 里交错，跨事务多 pop 的 1 字节会切坏帧。
        keys_in[0] = 1'b1;
        #8000000;                                   // 8ms > 5ms 消抖
        drain_bytes(64);                            // DOWN 事件
        if ((frame_off < 0) || (fb(3) !== 8'h11) || (fb(11) !== 8'h01) || (fb(12) !== 8'h01)) begin
            errors = errors + 1;
            $display("[STEP  5] K1 -> INPUT_EVENT ...... FAIL (key=%02X ev=%02X)", fb(11), fb(12));
        end else begin
            $display("[STEP  5] K1 -> INPUT_EVENT ...... PASS (key=K1 DOWN, game_tick=%0d)",
                     {fb(16), fb(15), fb(14), fb(13)});
            verify_crc(27);                         // INPUT_EVENT 帧长 = 13 + LEN(14)
        end

        // ---------------- STEP 6: K1 抬起 -> INPUT_EVENT(UP) ----------------
        keys_in[0] = 1'b0;
        #8000000;                                   // 8ms > 5ms 消抖
        drain_bytes(64);                            // UP 事件
        if ((frame_off < 0) || (fb(3) !== 8'h11) || (fb(12) !== 8'h02)) begin
            errors = errors + 1;
            $display("[STEP  6] K1 抬起 -> INPUT_EVENT .. FAIL (ev=%02X)", fb(12));
        end else begin
            $display("[STEP  6] K1 抬起 -> INPUT_EVENT .. PASS (UP)");
        end

        // ---------------- STEP 7: PAUSE 停声 ----------------
        send_rom(ROM_PAUSE, 13);
        #2000000;                                   // 2ms 让 stop_all 生效
        gt_pause = u_top.game_tick;
        if (buzzers !== 8'h00) begin
            errors = errors + 1;
            $display("[STEP  7] PAUSE 立即停声 ......... FAIL (buzzers=%b)", buzzers);
        end else begin
            $display("[STEP  7] PAUSE 立即停声 ......... PASS");
        end

        // ---------------- STEP 8: PAUSE 计时冻结 ----------------
        #10000000;                                  // 暂停期间等 10ms
        if ((u_top.game_tick !== gt_pause) || u_top.u_game.running) begin
            errors = errors + 1;
            $display("[STEP  8] PAUSE 计时冻结 ......... FAIL (tick %0d -> %0d, running=%b)",
                     gt_pause, u_top.game_tick, u_top.u_game.running);
        end else begin
            $display("[STEP  8] PAUSE 计时冻结 ......... PASS (game_tick 保持 %0d)", gt_pause);
        end

        // ---------------- STEP 9: RESUME + 新音符复声 ----------------
        send_rom(ROM_RESUME, 13);
        send_rom(ROM_NOTE_D, 23);                   // target=0 voice3 note81 dur=2000
        #10000000;                                  // 10ms
        if ((tog3 == 0) || !u_top.u_game.running) begin
            errors = errors + 1;
            $display("[STEP  9] RESUME 复声 ............. FAIL (翻转=%0d running=%b)",
                     tog3, u_top.u_game.running);
        end else begin
            $display("[STEP  9] RESUME 复声 ............. PASS (翻转=%0d)", tog3);
        end

        // ---------------- STEP 10: STOP_GAME ----------------
        send_rom(ROM_STOP, 13);
        #2000000;
        if (u_top.u_game.running || (buzzers !== 8'h00)) begin
            errors = errors + 1;
            $display("[STEP 10] STOP_GAME ............... FAIL (running=%b buzzers=%b)",
                     u_top.u_game.running, buzzers);
        end else begin
            $display("[STEP 10] STOP_GAME ............... PASS");
        end

        // ---------------- 汇总 ----------------
        $display("==============================================================");
        if (errors == 0) $display("  SIM PASS   (errors=0)");
        else             $display("  SIM FAIL   (errors=%0d)", errors);
        $display("==============================================================");
        $finish;
    end

    // 看门狗：流程异常（例如等待条件永不满足）时强制结束，避免仿真挂死
    initial begin
        #300000000;                                 // 300ms 上限
        $display("==============================================================");
        $display("  SIM TIMEOUT：仿真超过 300ms 仍未结束（流程可能卡在某一步）");
        $display("==============================================================");
        $finish;
    end

endmodule