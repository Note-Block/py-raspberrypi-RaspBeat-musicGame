// tb_builder: 仿真 packet_builder 生成 PONG 的完整字节流。
`timescale 1ns / 1ps
module tb_builder;

    reg clk = 0;
    reg rst = 1;
    reg send_pong = 0;
    wire tx_push;
    wire [7:0] tx_byte;
    wire tx_full = 1'b0;

    packet_builder u_builder(.clk(clk), .rst(rst),
        .send_pong(send_pong), .send_input_event(1'b0),
        .ev_key(3'b0), .ev_type(1'b0), .ev_game_tick(32'b0),
        .ev_system_tick(32'b0), .ev_seq(32'b0),
        .send_time_status(1'b0), .status_game_tick(32'b0),
        .status_system_tick(32'b0), .pkt_sequence(32'b0),
        .tx_push(tx_push), .tx_byte(tx_byte), .tx_full(tx_full));

    always #5 clk = ~clk;

    initial begin
        #100 rst = 0;
        #1000;
        send_pong = 1;
        #30;
        send_pong = 0;
        #500;
        $finish;
    end

    always @(posedge clk) begin
        if (tx_push) $display("%0t: tx_byte=%h", $time, tx_byte);
        if (send_pong) $display("%0t: send_pong=1 state=%0d", $time, u_builder.state);
    end

endmodule
