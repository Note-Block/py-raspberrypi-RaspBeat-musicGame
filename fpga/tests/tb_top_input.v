// tb_top_input: 顶层仿真——验证按键按下/松开产生 INPUT_EVENT 包进入 tx_fifo。
// 流程：复位 -> K1 按下 6ms -> 松开 -> 等待 -> 检查 tx_fifo 内容（应为 INPUT_EVENT 包）。
`timescale 1ns / 1ps
module tb_top_input;

    reg clk100 = 0;
    reg [4:0] keys_in = 5'b0;
    reg spi_sclk = 0;
    reg spi_mosi = 0;
    reg spi_cs = 1;
    wire spi_miso;
    wire [7:0] buzzers;

    top u_top(.clk100(clk100), .keys_in(keys_in),
              .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_miso(spi_miso),
              .spi_cs(spi_cs), .buzzers(buzzers));

    always #5 clk100 = ~clk100;  // 100MHz

    // 发送一个 SPI 字节（SPI Mode 0）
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

    // 发送 TIME_REQ 包（13 字节），模拟 poll()
    task send_time_req;
        begin
            spi_cs = 0;
            #1000;
            send_byte(8'h52);
            send_byte(8'h50);
            send_byte(8'h01);
            send_byte(8'h0F);
            send_byte(8'h00);
            send_byte(8'h00);
            send_byte(8'h00);
            send_byte(8'h01);
            send_byte(8'h00);
            send_byte(8'h00);
            send_byte(8'h00);
            send_byte(8'h27);
            send_byte(8'h5C);
            spi_cs = 1;
            #1000;
        end
    endtask

    // drain：发 n 个空字节
    task drain;
        input integer n;
        integer i;
        begin
            spi_cs = 0;
            #1000;
            for (i = 0; i < n; i = i + 1) begin
                send_byte(8'h00);
            end
            spi_cs = 1;
            #1000;
        end
    endtask

    // 打印 tx_fifo 内容
    task dump_txf;
        input integer n;
        integer i;
        begin
            for (i = 0; i < n; i = i + 1) begin
                $display("txf[%0d] = %h", i, u_top.u_txf.mem[i]);
            end
        end
    endtask

    initial begin
        // 等待复位释放（top 内部 rst_cnt 1024 周期 = 10240ns）
        #20000;

        $display("=== 依次按 K1~K5 ===");
        begin : key_loop
            integer kk;
            for (kk = 0; kk < 5; kk = kk + 1) begin
                keys_in = (5'b00001 << kk);
                #6000000;  // 6ms 按下
                keys_in = 5'b00000;
                #6000000;  // 6ms 松开（debounce + builder）
            end
        end

        $display("tx_fifo wr_ptr=%0d rd_ptr=%0d empty=%b", u_top.u_txf.wr_ptr, u_top.u_txf.rd_ptr, u_top.u_txf.empty);
        $display("ififo wr_ptr=%0d rd_ptr=%0d empty=%b", u_top.u_ievf.wr_ptr, u_top.u_ievf.rd_ptr, u_top.u_ievf.empty);

        // 期望：5 键 × 2 事件（DOWN+UP）× 28 字节 = 280 字节
        dump_txf(280);

        $finish;
    end

    // 监控关键信号
    initial begin
        $monitor("%0t: ififo_empty=%b builder_busy=%b b_input_event=%b b_pong=%b b_time_status=%b",
                 $time, u_top.u_ievf.empty, u_top.builder_busy,
                 u_top.b_input_event, u_top.b_pong, u_top.b_time_status);
    end

endmodule
