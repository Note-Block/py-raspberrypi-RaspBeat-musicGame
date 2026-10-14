// input_event_fifo: 输入事件 FIFO。
// 事件：key_id(3, K1=1..K5=5), type(2, DOWN=1/UP=2), game_tick(32), system_tick(32), sequence(32)。
// 满时置 overflow，不静默覆盖旧输入。
`timescale 1ns / 1ps
module input_event_fifo #(
    parameter DEPTH = 64
)(
    input  wire        clk,
    input  wire        rst,
    input  wire        push,
    input  wire [2:0]  key_id,
    input  wire [1:0]  ev_type,      // 1=DOWN 2=UP
    input  wire [31:0] game_tick,
    input  wire [31:0] system_tick,
    input  wire [31:0] sequence,
    input  wire        pop,
    output wire [2:0]  o_key_id,      // first-word fall-through：组合读队首
    output wire [1:0]  o_type,
    output wire [31:0] o_game_tick,
    output wire [31:0] o_system_tick,
    output wire [31:0] o_sequence,
    output wire        empty,
    output wire        full,
    output reg         overflow
);
    localparam ADDR_W = $clog2(DEPTH);
    reg [2:0]  mem_key [0:DEPTH-1];
    reg [1:0]  mem_type [0:DEPTH-1];
    reg [31:0] mem_game [0:DEPTH-1];
    reg [31:0] mem_sys  [0:DEPTH-1];
    reg [31:0] mem_seq  [0:DEPTH-1];

    reg [ADDR_W:0] wr_ptr, rd_ptr;  // 多一位便于判断满/空

    wire fifo_full  = (wr_ptr[ADDR_W-1:0] == rd_ptr[ADDR_W-1:0]) && (wr_ptr[ADDR_W] != rd_ptr[ADDR_W]);
    wire fifo_empty = (wr_ptr == rd_ptr);

    assign full  = fifo_full;
    assign empty = fifo_empty;

    // first-word fall-through：组合读队首（pop 生效前 o_* 即为当前队首事件）
    assign o_key_id      = mem_key [rd_ptr[ADDR_W-1:0]];
    assign o_type        = mem_type[rd_ptr[ADDR_W-1:0]];
    assign o_game_tick   = mem_game[rd_ptr[ADDR_W-1:0]];
    assign o_system_tick = mem_sys [rd_ptr[ADDR_W-1:0]];
    assign o_sequence    = mem_seq [rd_ptr[ADDR_W-1:0]];

    always @(posedge clk) begin
        if (rst) begin
            wr_ptr <= 0;
            rd_ptr <= 0;
            overflow <= 1'b0;
        end else begin
            if (push && !fifo_full) begin
                mem_key [wr_ptr[ADDR_W-1:0]] <= key_id;
                mem_type[wr_ptr[ADDR_W-1:0]] <= ev_type;
                mem_game[wr_ptr[ADDR_W-1:0]] <= game_tick;
                mem_sys [wr_ptr[ADDR_W-1:0]] <= system_tick;
                mem_seq [wr_ptr[ADDR_W-1:0]] <= sequence;
                wr_ptr <= wr_ptr + 1'b1;
            end else if (push && fifo_full) begin
                overflow <= 1'b1;
            end
            if (pop && !fifo_empty) begin
                rd_ptr <= rd_ptr + 1'b1;
            end
        end
    end

endmodule
