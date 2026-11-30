// ============================================================================
// tb_demo_top: 全链路演示仿真（用于论文截图）
//   SPI 握手 -> PING/PONG -> PREPARE -> START -> 3 个 AUDIO_NOTE ->
//   按键 K1 -> INPUT_EVENT -> PAUSE（计时冻结/停声）-> RESUME -> STOP
//
// 使用：在 Vivado 中把本文件加入 Simulation Sources，与 top.v 及全部
// fpga/src/**/*.v 一起仿真，Run Behavioral Simulation 即可。
//
// 【波形窗口建议添加的信号】按下面的路径逐个 Add to Wave：
//   tb.u_top.u_game.game_tick       游戏时间戳（START 后每 100us +1）
//   tb.u_top.u_game.running         计时器运行标志
//   tb.u_top.game_start / game_pause / game_resume / game_stop
//   tb.u_top.buzzers[7:0]           8 路发声输出（NOTE 到期后对应位变方波）
//   tb.u_top.leds[4:0]              按键指示（K1 按下时 leds[0]=1）
//   tb.u_top.parser_diag            解析诊断字节（0xAA=空闲 0x50=收到有效包）
//   tb.u_top.u_af.empty             音频事件 FIFO 空标志
//   tb.u_top.u_sched.fifo_pop       调度器取出事件
//   tb.u_top.u_sched.start_pulse    发声启动脉冲
//   tb.u_top.u_sched.stop_pulse     发声停止脉冲
//   tb.u_top.u_ievf.empty           输入事件 FIFO 空标志
//   tb.u_top.b_input_event          输入事件送往构造器
//   tb.mosi / tb.cs / tb.miso       SPI 总线（miso 上可见响应包）
//
// 【关注的变化时刻】
//   1. PING 发完后（约 20us 后）parser_diag 变 0x50，miso 上出现 PONG 包；
//   2. START 后 game_tick 开始每 100us 递增；
//   3. NOTE0 target=0：发完即响，buzzers[0] 变 440Hz 方波；
//      NOTE1 target=2000：200ms 后 buzzers[1] 起振；
//      NOTE2 target=4000：400ms 后 buzzers[2] 起振；
//   4. keys_in[0] 按下 5ms 消抖后 leds[0]=1，随后 miso 上出现 INPUT_EVENT 包；
//   5. PAUSE：game_tick 冻结，buzzers 全部拉低（停声），但事件 FIFO 不清空；
//   6. RESUME：game_tick 继续，未到期事件照常触发；
//   7. STOP：running 拉低，发声停止。
// ============================================================================
`timescale 1ns / 1ps
module tb_demo_top;

    reg clk100 = 0;
    reg [4:0] keys_in = 5'b00000;
    reg sclk = 0;
    reg mosi = 0;
    reg cs = 1;
    wire miso;
    wire [7:0] buzzers;
    wire [4:0] leds;

    top u_top(
        .clk100   (clk100),
        .keys_in  (keys_in),
        .spi_sclk (sclk),
        .spi_mosi (mosi),
        .spi_cs   (cs),
        .spi_miso (miso),
        .buzzers  (buzzers),
        .leds     (leds)
    );

    always #5 clk100 = ~clk100;    // 100 MHz

    integer err_cnt = 0;

    // ---- SPI 主机任务（Mode 0，与 tb_spi2 相同的位时序） ----
    task send_bit;
        input bitval;
        begin
            mosi = bitval;
            #1000;      // SCLK 低
            sclk = 1;   // 上升沿（从机采样 MOSI）
            #1000;
            sclk = 0;   // 下降沿（从机更新 MISO）
            #1000;
        end
    endtask

    task send_byte;
        input [7:0] byteval;
        integer i;
        begin
            for (i = 0; i < 8; i = i + 1) begin
                send_bit(byteval[7 - i]);   // MSB first
            end
        end
    endtask

    // 发送一个完整报文（bytes 为字节数组，nbytes 为长度）
    task send_packet;
        input integer nbytes;
        input [7:0] pkt [0:25];
        integer b;
        begin
            cs = 0;
            #2000;
            for (b = 0; b < nbytes; b = b + 1)
                send_byte(pkt[b]);
            cs = 1;
            #30000;      // 等 CS 高 + 2048 周期响应窗口 + 留出响应构造时间
        end
    endtask

    // 读回 nbytes 字节（miso），存到 rxbuf 并打印十六进制
    task drain_bytes;
        input integer nbytes;
        output [7:0] rxbuf [0:31];
        integer b, i;
        reg [7:0] val;
        begin
            cs = 0;
            #2000;
            for (b = 0; b < nbytes; b = b + 1) begin
                val = 0;
                for (i = 0; i < 8; i = i + 1) begin
                    mosi = 0;
                    #1000;
                    sclk = 1;
                    val = {val[6:0], miso};
                    #1000;
                    sclk = 0;
                    #1000;
                end
                rxbuf[b] = val;
            end
            cs = 1;
            #1000;
        end
    endtask

    task print_hex;
        input [7:0] buf [0:31];
        input integer n;
        integer b;
        begin
            $write("%0t MISODAT: ", $time);
            for (b = 0; b < n; b = b + 1) $write("%02X ", buf[b]);
            $write("\n");
        end
    endtask

    // ---- 报文数据（CRC 已用 python 校验） ----
    // PING      : 52 50 01 01 00 00 00 01 00 00 00 36 C2
    // PREPARE   : 52 50 01 06 00 00 00 02 00 00 00 F2 9E
    // START     : 52 50 01 07 00 00 00 03 00 00 00 95 AF
    // TIME_REQ  : 52 50 01 0F 00 00 00 04 00 00 00 62 E0
    // PAUSE     : 52 50 01 08 00 00 00 05 00 00 00 CE 51
    // RESUME    : 52 50 01 09 00 00 00 06 00 00 00 C1 8D
    // STOP      : 52 50 01 0A 00 00 00 07 00 00 00 00 33
    // NOTE0     : 52 50 01 0B 00 0A 00 08 00 00 00 00 00 00 00 00 45 88 13 00 00 13 56
    //   target=0      voice=0 note=69(A4) dur=5000
    // NOTE1     : 52 50 01 0B 00 0A 00 09 00 00 00 D0 07 00 00 01 48 B8 0B 00 00 90 3C
    //   target=2000   voice=1 note=72(C5) dur=3000
    // NOTE2     : 52 50 01 0B 00 0A 00 0A 00 00 00 A0 0F 00 00 02 4C D0 07 00 00 DB A9
    //   target=4000   voice=2 note=76(E5) dur=2000
    reg [7:0] pkt_ping    [0:12];
    reg [7:0] pkt_prepare [0:12];
    reg [7:0] pkt_start   [0:12];
    reg [7:0] pkt_time    [0:12];
    reg [7:0] pkt_pause   [0:12];
    reg [7:0] pkt_resume  [0:12];
    reg [7:0] pkt_stop    [0:12];
    reg [7:0] pkt_note    [0:22];
    reg [7:0] rxbuf [0:31];

    initial begin
        pkt_ping[0]=8'h52; pkt_ping[1]=8'h50; pkt_ping[2]=8'h01; pkt_ping[3]=8'h01;
        pkt_ping[4]=8'h00; pkt_ping[5]=8'h00; pkt_ping[6]=8'h00; pkt_ping[7]=8'h01;
        pkt_ping[8]=8'h00; pkt_ping[9]=8'h00; pkt_ping[10]=8'h00; pkt_ping[11]=8'h36; pkt_ping[12]=8'hC2;

        pkt_prepare[0]=8'h52; pkt_prepare[1]=8'h50; pkt_prepare[2]=8'h01; pkt_prepare[3]=8'h06;
        pkt_prepare[4]=8'h00; pkt_prepare[5]=8'h00; pkt_prepare[6]=8'h00; pkt_prepare[7]=8'h02;
        pkt_prepare[8]=8'h00; pkt_prepare[9]=8'h00; pkt_prepare[10]=8'h00; pkt_prepare[11]=8'hF2; pkt_prepare[12]=8'h9E;

        pkt_start[0]=8'h52; pkt_start[1]=8'h50; pkt_start[2]=8'h01; pkt_start[3]=8'h07;
        pkt_start[4]=8'h00; pkt_start[5]=8'h00; pkt_start[6]=8'h00; pkt_start[7]=8'h03;
        pkt_start[8]=8'h00; pkt_start[9]=8'h00; pkt_start[10]=8'h00; pkt_start[11]=8'h95; pkt_start[12]=8'hAF;

        pkt_time[0]=8'h52; pkt_time[1]=8'h50; pkt_time[2]=8'h01; pkt_time[3]=8'h0F;
        pkt_time[4]=8'h00; pkt_time[5]=8'h00; pkt_time[6]=8'h00; pkt_time[7]=8'h04;
        pkt_time[8]=8'h00; pkt_time[9]=8'h00; pkt_time[10]=8'h00; pkt_time[11]=8'h62; pkt_time[12]=8'hE0;

        pkt_pause[0]=8'h52; pkt_pause[1]=8'h50; pkt_pause[2]=8'h01; pkt_pause[3]=8'h08;
        pkt_pause[4]=8'h00; pkt_pause[5]=8'h00; pkt_pause[6]=8'h00; pkt_pause[7]=8'h05;
        pkt_pause[8]=8'h00; pkt_pause[9]=8'h00; pkt_pause[10]=8'h00; pkt_pause[11]=8'hCE; pkt_pause[12]=8'h51;

        pkt_resume[0]=8'h52; pkt_resume[1]=8'h50; pkt_resume[2]=8'h01; pkt_resume[3]=8'h09;
        pkt_resume[4]=8'h00; pkt_resume[5]=8'h00; pkt_resume[6]=8'h00; pkt_resume[7]=8'h06;
        pkt_resume[8]=8'h00; pkt_resume[9]=8'h00; pkt_resume[10]=8'h00; pkt_resume[11]=8'hC1; pkt_resume[12]=8'h8D;

        pkt_stop[0]=8'h52; pkt_stop[1]=8'h50; pkt_stop[2]=8'h01; pkt_stop[3]=8'h0A;
        pkt_stop[4]=8'h00; pkt_stop[5]=8'h00; pkt_stop[6]=8'h00; pkt_stop[7]=8'h07;
        pkt_stop[8]=8'h00; pkt_stop[9]=8'h00; pkt_stop[10]=8'h00; pkt_stop[11]=8'h00; pkt_stop[12]=8'h33;

        // NOTE0：target=0, voice=0, note=69, dur=5000
        pkt_note[0]=8'h52; pkt_note[1]=8'h50; pkt_note[2]=8'h01; pkt_note[3]=8'h0B;
        pkt_note[4]=8'h00; pkt_note[5]=8'h0A; pkt_note[6]=8'h00; pkt_note[7]=8'h08;
        pkt_note[8]=8'h00; pkt_note[9]=8'h00; pkt_note[10]=8'h00; pkt_note[11]=8'h00;
        pkt_note[12]=8'h00; pkt_note[13]=8'h00; pkt_note[14]=8'h00; pkt_note[15]=8'h00;
        pkt_note[16]=8'h45; pkt_note[17]=8'h88; pkt_note[18]=8'h13; pkt_note[19]=8'h00;
        pkt_note[20]=8'h00; pkt_note[21]=8'h13; pkt_note[22]=8'h56;
    end

    // ---- 主流程 ----
    integer b;
    initial begin
        // 等待 top 内部上电复位完成（1024 周期 = 10.24us）
        #20000;
        $display("==================================================");
        $display(" t=%0t : 内部复位完成，开始 SPI 握手", $time);

        $display(" t=%0t : [1] 发送 PING", $time);
        send_packet(13, pkt_ping);
        drain_bytes(16, rxbuf);
        print_hex(rxbuf, 16);
        if (rxbuf[0] == 8'h52 && rxbuf[1] == 8'h50 && rxbuf[3] == 8'h02) begin
            $display("      -> 收到 PONG，握手成功");
        end else begin
            $display("      -> ERROR: 未收到 PONG"); err_cnt = err_cnt + 1;
        end

        $display(" t=%0t : [2] PREPARE_GAME（清空队列，停声）", $time);
        send_packet(13, pkt_prepare);

        $display(" t=%0t : [3] START_GAME（game_tick 从 0 起走）", $time);
        send_packet(13, pkt_start);

        $display(" t=%0t : [4] 下发 3 个 AUDIO_NOTE（target=0/2000/4000）", $time);
        send_packet(23, pkt_note);
        // NOTE1 / NOTE2 复用 NOTE0 的缓冲改写
        pkt_note[7]=8'h09;                 // seq=9
        pkt_note[11]=8'hD0; pkt_note[12]=8'h07; pkt_note[13]=8'h00; pkt_note[14]=8'h00;   // target=2000
        pkt_note[15]=8'h01; pkt_note[16]=8'h48; pkt_note[17]=8'hB8; pkt_note[18]=8'h0B;   // voice=1 note=72 dur=3000
        pkt_note[19]=8'h00; pkt_note[20]=8'h00; pkt_note[21]=8'h90; pkt_note[22]=8'h3C;
        send_packet(23, pkt_note);
        pkt_note[7]=8'h0A;                 // seq=10
        pkt_note[11]=8'hA0; pkt_note[12]=8'h0F; pkt_note[13]=8'h00; pkt_note[14]=8'h00;   // target=4000
        pkt_note[15]=8'h02; pkt_note[16]=8'h4C; pkt_note[17]=8'hD0; pkt_note[18]=8'h07;   // voice=2 note=76 dur=2000
        pkt_note[19]=8'h00; pkt_note[20]=8'h00; pkt_note[21]=8'hDB; pkt_note[22]=8'hA9;
        send_packet(23, pkt_note);

        $display(" t=%0t : [5] 等 150ms（target=0 的 NOTE0 应立即发声）", $time);
        #150000;

        $display(" t=%0t : [6] TIME_REQ 查询时间", $time);
        send_packet(13, pkt_time);
        drain_bytes(16, rxbuf);
        print_hex(rxbuf, 16);
        if (rxbuf[0] == 8'h52 && rxbuf[1] == 8'h50 && rxbuf[3] == 8'h10) begin
            $display("      -> 收到 TIME_STATUS：game=%08X sys=%08X",
                     {rxbuf[11],rxbuf[12],rxbuf[13],rxbuf[14]},
                     {rxbuf[15],rxbuf[16],rxbuf[17],rxbuf[18]});
        end else begin
            $display("      -> ERROR: 未收到 TIME_STATUS"); err_cnt = err_cnt + 1;
        end

        $display(" t=%0t : [7] 按下 K1（保持 50ms）", $time);
        keys_in[0] = 1'b1;
        #50000;
        keys_in[0] = 1'b0;
        #30000;
        drain_bytes(16, rxbuf);
        print_hex(rxbuf, 16);
        if (rxbuf[0] == 8'h52 && rxbuf[1] == 8'h50 && rxbuf[3] == 8'h11) begin
            $display("      -> 收到 INPUT_EVENT（K1 按下）");
        end else begin
            $display("      -> ERROR: 未收到 INPUT_EVENT"); err_cnt = err_cnt + 1;
        end

        $display(" t=%0t : [8] PAUSE（game_tick 冻结、蜂鸣器停声）", $time);
        send_packet(13, pkt_pause);
        #50000;

        $display(" t=%0t : [9] RESUME（计时继续，未到期事件照常触发）", $time);
        send_packet(13, pkt_resume);
        #200000;

        $display(" t=%0t : [10] STOP_GAME", $time);
        send_packet(13, pkt_stop);
        #50000;

        if (err_cnt == 0)
            $display("==================================================");
        else
            $display("================ ERRORS = %0d ===================", err_cnt);
        $display(" t=%0t : 演示结束（err=%0d）", $time, err_cnt);
        $finish;
    end

    // 控制台监控关键状态（截图时也可直接看 Tcl Console 输出）
    initial begin
        $monitor("%0t: gtick=%0d run=%b buzz=%08b led=%05b parser_diag=%02X fifo_empty=%b",
                 $time,
                 u_top.u_game.game_tick,
                 u_top.u_game.running,
                 buzzers,
                 leds,
                 u_top.parser_diag,
                 u_top.u_af.empty);
    end

endmodule
