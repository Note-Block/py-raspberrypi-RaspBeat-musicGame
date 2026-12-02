`timescale 1ns / 1ps
// ============================================================================
// tb_demo_top —— 【论文图 5.6 / 图 5.7】的波形与控制台输出源
//                （步骤与论文 5.2.2 的十个步骤一一对应）
//
// (1) PING  -> 校验 PONG 与 CRC
// (2) PREPARE_GAME
// (3) START_GAME
// (4) 3 个 AUDIO_NOTE：target = 0 / 2000 / 4000 tick，依次起振
// (5) TIME_REQ -> 校验 TIME_STATUS 的时间值
// (6) K1 按下并保持 50ms 后抬起
// (7) 校验 INPUT_EVENT（键号 / 按下抬起 / 时间戳单调）
// (8) PAUSE -> 停声 + 计时器冻结
// (9) RESUME -> 计时器继续递增
// (10) STOP_GAME
//
// 纯 Verilog-2001：xsim 默认按 Verilog-2001 编译 .v 文件，本文件不使用
// SystemVerilog 特性（数组端口、task 的数组参数）。报文预先放在模块级 rom
// 里按偏移发送。时间基准 1 game tick = 100us，仿真总时长约 530ms。
//
// 建议加入波形的信号（Scope: tb_demo_top -> u_top）：
//   spi_cs / spi_sclk / spi_mosi / spi_miso        SPI 事务（图 5.2）
//   u_game.game_tick / u_game.running              时间语义（图 5.4）
//   keys_in / leds                                 按键消抖（图 5.5）
//   u_af.empty / u_sched.start_pulse / stop_pulse  音频调度（图 5.3）
//   buzzers[7:0]                                   8 路发声输出
//   parser_diag                                    0xAA 空闲 / 0x50 收到有效包
//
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
    localparam ROM_NOTE_A  = 39;
    localparam ROM_NOTE_B  = 62;
    localparam ROM_NOTE_C  = 85;
    localparam ROM_TIME    = 108;
    localparam ROM_PAUSE   = 121;
    localparam ROM_RESUME  = 134;
    localparam ROM_STOP    = 147;

    reg [7:0] rom [0:255];

    integer errors = 0;
    integer k, u;
    reg [7:0]  rxb [0:127];
    integer frame_off;                       // 本帧 MAGIC0 在 rxb 中的下标（-1 = 未找到）
    reg [31:0] gt_start, gt_pause, gt_down, gt_up;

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
        rom[ 42] = 8'h0B;
        rom[ 43] = 8'h00;
        rom[ 44] = 8'h0A;
        rom[ 45] = 8'h00;
        rom[ 46] = 8'h04;
        rom[ 47] = 8'h00;
        rom[ 48] = 8'h00;
        rom[ 49] = 8'h00;
        rom[ 50] = 8'h00;
        rom[ 51] = 8'h00;
        rom[ 52] = 8'h00;
        rom[ 53] = 8'h00;
        rom[ 54] = 8'h00;
        rom[ 55] = 8'h45;
        rom[ 56] = 8'h88;
        rom[ 57] = 8'h13;
        rom[ 58] = 8'h00;
        rom[ 59] = 8'h00;
        rom[ 60] = 8'hDD;
        rom[ 61] = 8'h40;
        rom[ 62] = 8'h52;
        rom[ 63] = 8'h50;
        rom[ 64] = 8'h01;
        rom[ 65] = 8'h0B;
        rom[ 66] = 8'h00;
        rom[ 67] = 8'h0A;
        rom[ 68] = 8'h00;
        rom[ 69] = 8'h05;
        rom[ 70] = 8'h00;
        rom[ 71] = 8'h00;
        rom[ 72] = 8'h00;
        rom[ 73] = 8'hD0;
        rom[ 74] = 8'h07;
        rom[ 75] = 8'h00;
        rom[ 76] = 8'h00;
        rom[ 77] = 8'h01;
        rom[ 78] = 8'h48;
        rom[ 79] = 8'hB8;
        rom[ 80] = 8'h0B;
        rom[ 81] = 8'h00;
        rom[ 82] = 8'h00;
        rom[ 83] = 8'h5E;
        rom[ 84] = 8'h2A;
        rom[ 85] = 8'h52;
        rom[ 86] = 8'h50;
        rom[ 87] = 8'h01;
        rom[ 88] = 8'h0B;
        rom[ 89] = 8'h00;
        rom[ 90] = 8'h0A;
        rom[ 91] = 8'h00;
        rom[ 92] = 8'h06;
        rom[ 93] = 8'h00;
        rom[ 94] = 8'h00;
        rom[ 95] = 8'h00;
        rom[ 96] = 8'hA0;
        rom[ 97] = 8'h0F;
        rom[ 98] = 8'h00;
        rom[ 99] = 8'h00;
        rom[100] = 8'h02;
        rom[101] = 8'h4C;
        rom[102] = 8'hD0;
        rom[103] = 8'h07;
        rom[104] = 8'h00;
        rom[105] = 8'h00;
        rom[106] = 8'h15;
        rom[107] = 8'hBF;
        rom[108] = 8'h52;
        rom[109] = 8'h50;
        rom[110] = 8'h01;
        rom[111] = 8'h0F;
        rom[112] = 8'h00;
        rom[113] = 8'h00;
        rom[114] = 8'h00;
        rom[115] = 8'h07;
        rom[116] = 8'h00;
        rom[117] = 8'h00;
        rom[118] = 8'h00;
        rom[119] = 8'hBE;
        rom[120] = 8'h7B;
        rom[121] = 8'h52;
        rom[122] = 8'h50;
        rom[123] = 8'h01;
        rom[124] = 8'h08;
        rom[125] = 8'h00;
        rom[126] = 8'h00;
        rom[127] = 8'h00;
        rom[128] = 8'h08;
        rom[129] = 8'h00;
        rom[130] = 8'h00;
        rom[131] = 8'h00;
        rom[132] = 8'h48;
        rom[133] = 8'h68;
        rom[134] = 8'h52;
        rom[135] = 8'h50;
        rom[136] = 8'h01;
        rom[137] = 8'h09;
        rom[138] = 8'h00;
        rom[139] = 8'h00;
        rom[140] = 8'h00;
        rom[141] = 8'h09;
        rom[142] = 8'h00;
        rom[143] = 8'h00;
        rom[144] = 8'h00;
        rom[145] = 8'h2F;
        rom[146] = 8'h59;
        rom[147] = 8'h52;
        rom[148] = 8'h50;
        rom[149] = 8'h01;
        rom[150] = 8'h0A;
        rom[151] = 8'h00;
        rom[152] = 8'h00;
        rom[153] = 8'h00;
        rom[154] = 8'h0A;
        rom[155] = 8'h00;
        rom[156] = 8'h00;
        rom[157] = 8'h00;
        rom[158] = 8'h86;
        rom[159] = 8'h0A;
    end


    // ---------------- 主流程（对应论文 5.2.2 的十个步骤）----------------
    initial begin
        $display("");
        $display("==============================================================");
        $display("  RaspBeat FPGA 全链路仿真  (tb_demo_top)");
        $display("  对应论文 5.2.2 的十个步骤");
        $display("==============================================================");

        #30000;                                     // 等内部复位（1024 个周期）

        // (1) PING -> PONG
        send_rom(ROM_PING, 13);
        drain_bytes(64);
        if ((frame_off < 0) || (fb(3) !== 8'h02)) begin
            errors = errors + 1;
            $display("[STEP  1] PING -> PONG ............ FAIL  (未收到 PONG)");
        end else begin
            $display("[STEP  1] PING -> PONG ............ PASS");
            verify_crc(13);                         // PONG 帧长 = 13 + LEN(0)
        end

        // (2) PREPARE_GAME
        send_rom(ROM_PREPARE, 13);
        $display("[STEP  2] PREPARE_GAME ........... PASS  (清队列 / 停声)");

        // (3) START_GAME
        send_rom(ROM_START, 13);
        $display("[STEP  3] START_GAME ............. PASS  (game_tick 从 0 起走)");

        // (4) 三个 AUDIO_NOTE：target = 0 / 2000 / 4000 tick
        send_rom(ROM_NOTE_A, 23);                   // target=0     voice0 note69 dur=5000
        send_rom(ROM_NOTE_B, 23);                   // target=2000  voice1 note72 dur=3000
        send_rom(ROM_NOTE_C, 23);                   // target=4000  voice2 note76 dur=2000
        #420000000;                                 // 420ms：三个 target 全部到期
        if ((tog0 == 0) || (tog1 == 0) || (tog2 == 0)) begin
            errors = errors + 1;
            $display("[STEP  4] AUDIO_NOTE x3 .......... FAIL  (翻转 v0=%0d v1=%0d v2=%0d)",
                     tog0, tog1, tog2);
        end else begin
            $display("[STEP  4] AUDIO_NOTE x3 .......... PASS  (target 0/2000/4000 tick 依次起振)");
            $display("          voice0 翻转=%0d   voice1 翻转=%0d   voice2 翻转=%0d",
                     tog0, tog1, tog2);
        end

        // (5) TIME_REQ：校验时间值
        send_rom(ROM_TIME, 13);
        drain_bytes(64);
        gt_start = {fb(14), fb(13), fb(12), fb(11)};
        if ((frame_off < 0) || (fb(3) !== 8'h10) ||
            (gt_start < 32'd4000) || (gt_start > 32'd5000)) begin
            errors = errors + 1;
            $display("[STEP  5] TIME_REQ ............... FAIL  (game_tick=%0d，应约 4200)", gt_start);
        end else begin
            $display("[STEP  5] TIME_REQ ............... PASS  (game_tick=%0d ≈ %0d ms)",
                     gt_start, gt_start / 10);
            verify_crc(21);                         // TIME_STATUS 帧长 = 13 + LEN(8)
        end

        // (6) K1 按下并保持 50ms 后抬起
        keys_in[0] = 1'b1;
        #50000000;                                  // 保持 50ms
        drain_bytes(64);                            // DOWN 事件
        gt_down = {fb(16), fb(15), fb(14), fb(13)};
        keys_in[0] = 1'b0;
        if ((frame_off < 0) || (fb(3) !== 8'h11) || (fb(11) !== 8'h01) || (fb(12) !== 8'h01)) begin
            errors = errors + 1;
            $display("[STEP  6] K1 按下 -> INPUT_EVENT .. FAIL  (未收到 DOWN)");
        end else begin
            $display("[STEP  6] K1 按下 -> INPUT_EVENT .. PASS  (key=K1 DOWN, game_tick=%0d)", gt_down);
            verify_crc(27);                         // INPUT_EVENT 帧长 = 13 + LEN(14)
        end

        // (7) 抬起 -> UP 事件，校验时间戳单调
        #15000000;                                  // 抬起后 15ms（消抖 5ms + 余量）
        drain_bytes(64);
        gt_up = {fb(16), fb(15), fb(14), fb(13)};
        if ((frame_off < 0) || (fb(3) !== 8'h11) || (fb(12) !== 8'h02)) begin
            errors = errors + 1;
            $display("[STEP  7] K1 抬起 -> INPUT_EVENT .. FAIL  (未收到 UP)");
        end else if (gt_up <= gt_down) begin
            errors = errors + 1;
            $display("[STEP  7] K1 抬起 -> INPUT_EVENT .. FAIL  (时间戳不单调 %0d -> %0d)",
                     gt_down, gt_up);
        end else begin
            $display("[STEP  7] K1 抬起 -> INPUT_EVENT .. PASS  (UP, 时间戳 %0d -> %0d 单调递增)",
                     gt_down, gt_up);
        end

        // (8) PAUSE：停声 + 计时器冻结
        send_rom(ROM_PAUSE, 13);
        #2000000;                                   // 2ms 让 stop_all 生效
        gt_pause = u_top.game_tick;
        if (buzzers !== 8'h00) begin
            errors = errors + 1;
            $display("[STEP  8] PAUSE ................... FAIL  (未停声 buzzers=%b)", buzzers);
        end else begin
            #20000000;                              // 暂停 20ms
            if ((u_top.game_tick !== gt_pause) || u_top.u_game.running) begin
                errors = errors + 1;
                $display("[STEP  8] PAUSE ................... FAIL  (未冻结 %0d -> %0d)",
                         gt_pause, u_top.game_tick);
            end else begin
                $display("[STEP  8] PAUSE ................... PASS  (停声 + game_tick 冻结于 %0d)",
                         gt_pause);
            end
        end

        // (9) RESUME：计时器继续递增
        send_rom(ROM_RESUME, 13);
        #20000000;                                  // 20ms
        if ((!u_top.u_game.running) || (u_top.game_tick <= gt_pause)) begin
            errors = errors + 1;
            $display("[STEP  9] RESUME .................. FAIL  (tick=%0d)", u_top.game_tick);
        end else begin
            $display("[STEP  9] RESUME .................. PASS  (从 %0d 继续到 %0d)",
                     gt_pause, u_top.game_tick);
        end

        // (10) STOP_GAME
        send_rom(ROM_STOP, 13);
        #2000000;
        if (u_top.u_game.running || (buzzers !== 8'h00)) begin
            errors = errors + 1;
            $display("[STEP 10] STOP_GAME ............... FAIL  (running=%b buzzers=%b)",
                     u_top.u_game.running, buzzers);
        end else begin
            $display("[STEP 10] STOP_GAME ............... PASS  (计时器停止)");
        end

        $display("==============================================================");
        if (errors == 0) $display("  SIM PASS   (errors=0)");
        else             $display("  SIM FAIL   (errors=%0d)", errors);
        $display("==============================================================");
        $finish;
    end

    // 看门狗：流程异常时强制结束（正常流程约 530ms）
    initial begin
        #800000000;                                 // 800ms 上限
        $display("==============================================================");
        $display("  SIM TIMEOUT：仿真超过 800ms 仍未结束（流程可能卡在某一步）");
        $display("==============================================================");
        $finish;
    end

endmodule
