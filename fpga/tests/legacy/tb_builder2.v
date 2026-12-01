// tb_builder2: 仿真 packet_builder + tx_fifo，检查 mem[0] 是否是 52。
`timescale 1ns / 1ps
module tb_builder2;

    reg clk = 0;
    reg rst = 1;
    reg send_pong = 0;
    wire tx_push;
    wire [7:0] tx_byte;
    wire tx_full;
    wire tx_empty;
    wire [7:0] tx_dout;
    reg tx_pop_in = 0;

    packet_builder u_builder(.clk(clk), .rst(rst),
        .send_pong(send_pong), .send_input_event(1'b0),
        .ev_key(3'b0), .ev_type(1'b0), .ev_game_tick(32'b0),
        .ev_system_tick(32'b0), .ev_seq(32'b0),
        .send_time_status(1'b0), .status_game_tick(32'b0),
        .status_system_tick(32'b0), .pkt_sequence(32'b0),
        .tx_push(tx_push), .tx_byte(tx_byte), .tx_full(tx_full));

    tx_fifo u_txf(.clk(clk), .rst(rst), .push(tx_push), .din(tx_byte),
                  .pop(tx_pop_in), .dout(tx_dout), .empty(tx_empty), .full(tx_full));

    always #5 clk = ~clk;

    initial begin
        #100 rst = 0;
        #1000;
        send_pong = 1;
        #30;
        send_pong = 0;
        #500;
        // 检查 tx_fifo 内容
        $display("wr_ptr=%0d rd_ptr=%0d empty=%b", u_txf.wr_ptr, u_txf.rd_ptr, tx_empty);
        $display("mem[0]=%h mem[1]=%h mem[2]=%h mem[3]=%h", u_txf.mem[0], u_txf.mem[1], u_txf.mem[2], u_txf.mem[3]);
        $display("mem[4]=%h mem[5]=%h mem[11]=%h mem[12]=%h", u_txf.mem[4], u_txf.mem[5], u_txf.mem[11], u_txf.mem[12]);
        $finish;
    end

endmodule
