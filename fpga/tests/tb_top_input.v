// tb_top_input: 顶层仿真——K1~K5 依次按下/松开，验证每个边沿都变成一条
// INPUT_EVENT 报文（key=1..5，type=1 DOWN / 2 UP），并通过 MISO 读出、校验 CRC。
//
// 读法：每产生一个事件就立刻做一次 SPI 事务读回（与真实驱动 poll() 一致）。
// 若把 10 条报文都堆在 tx_fifo 里再读，会因"每个事务多 pop 1 字节"而错位。
`timescale 1ns / 1ps
module tb_top_input;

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

    integer k, u, i, kk;
    integer errors = 0;
    integer frames = 0;
    reg [7:0] rxb [0:127];
    integer frame_off;

    function [7:0] fb;
        input integer rel;
        begin
            fb = rxb[frame_off + rel];
        end
    endfunction

    task sbit;
        input bitv;
        begin
            spi_mosi = bitv;
            #1000;
            spi_sclk = 1'b1;
            #1000;
            spi_sclk = 1'b0;
            #1000;
        end
    endtask

    task sbyte;
        input [7:0] d;
        begin
            for (k = 0; k < 8; k = k + 1) sbit(d[7 - k]);
        end
    endtask

    // 一次 SPI 事务：读 nbytes 字节，并在其中定位第一帧 MAGIC(52 50)
    task drain_scan;
        input integer nbytes;
        begin
            spi_cs = 1'b0;
            #2000;
            for (i = 0; i < nbytes; i = i + 1) begin
                rxb[i] = 8'h00;
                for (u = 0; u < 8; u = u + 1) begin
                    spi_mosi = 1'b0;
                    #1000;
                    spi_sclk = 1'b1;
                    #200;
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
            if (frame_off >= 0) frames = frames + 1;
        end
    endtask

    // 检查刚读到的帧：type=0x11，key/ev_type 符合预期，CRC 正确
    task expect_event;
        input [7:0] exp_key;
        input [7:0] exp_ev;
        reg [7:0] got_key, got_ev;
        reg [15:0] c;
        integer j;
        begin
            if (frame_off < 0) begin
                errors = errors + 1;
                $display("  FAIL: 未收到 INPUT_EVENT（期望 key=%0d ev=%0d）", exp_key, exp_ev);
            end else begin
                got_key = fb(11);
                got_ev  = fb(12);
                // CRC 覆盖 VERSION..PAYLOAD，帧长 = 13 + LEN(14) = 27
                c = 16'hFFFF;
                for (j = 2; j < 25; j = j + 1) begin
                    c = c ^ {fb(j), 8'h00};
                    for (u = 0; u < 8; u = u + 1) begin
                        if (c[15]) c = (c << 1) ^ 16'h1021;
                        else       c = (c << 1);
                    end
                end
                if (c !== {fb(26), fb(25)}) begin
                    errors = errors + 1;
                    $display("  FAIL: CRC 不符（计算 %04X，收到 %02X%02X）", c, fb(26), fb(25));
                end
                if ((fb(3) !== 8'h11) || (got_key !== exp_key) || (got_ev !== exp_ev)) begin
                    errors = errors + 1;
                    $display("  FAIL: type=%02X key=%0d ev=%0d，期望 key=%0d ev=%0d",
                             fb(3), got_key, got_ev, exp_key, exp_ev);
                end else begin
                    $display("  OK : key=%0d ev=%0d game_tick=%0d",
                             got_key, got_ev, {fb(16), fb(15), fb(14), fb(13)});
                end
            end
        end
    endtask

    initial begin
        $display("");
        $display("==============================================================");
        $display("  K1~K5 按键 -> INPUT_EVENT 报文验证  (tb_top_input)");
        $display("==============================================================");

        #20000;                                     // 等内部复位释放

        for (kk = 0; kk < 5; kk = kk + 1) begin
            $display(" K%0d 按下：", kk + 1);
            keys_in = 5'b00001 << kk;
            #8000000;                               // 8ms > 5ms 消抖
            drain_scan(64);
            expect_event(kk + 1, 8'h01);            // DOWN

            $display(" K%0d 松开：", kk + 1);
            keys_in = 5'b00000;
            #8000000;
            drain_scan(64);
            expect_event(kk + 1, 8'h02);            // UP
        end

        $display("==============================================================");
        if ((errors == 0) && (frames == 10))
            $display("  PASS  (收到 %0d 条 INPUT_EVENT，5 键 DOWN/UP 全部正确)", frames);
        else
            $display("  FAILED: errors=%0d frames=%0d（期望 10 条）", errors, frames);
        $display("==============================================================");
        $finish;
    end

endmodule
