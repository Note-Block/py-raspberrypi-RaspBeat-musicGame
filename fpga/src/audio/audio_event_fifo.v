// audio_event_fifo: 未来音乐事件 FIFO。
// 事件：target_tick(32), voice_id(3), midi_note(7), duration_tick(32)。
// 提供 empty/full 与 last_target（队列末事件时间，供 horizon 查询）。
`timescale 1ns / 1ps
module audio_event_fifo #(
    parameter DEPTH = 512
)(
    input  wire        clk,
    input  wire        rst,
    input  wire        push,
    input  wire [31:0] target_tick,
    input  wire [2:0]  voice_id,
    input  wire [6:0]  midi_note,
    input  wire [31:0] duration_tick,
    input  wire        pop,
    input  wire        clear,           // 清空队列（AUDIO_CLEAR）
    output wire [31:0] o_target_tick,   // first-word fall-through：组合读队首
    output wire [2:0]  o_voice_id,
    output wire [6:0]  o_midi_note,
    output wire [31:0] o_duration_tick,
    output wire        empty,
    output wire        full,
    output reg  [31:0] last_target
);
    localparam ADDR_W = $clog2(DEPTH);
    reg [31:0] m_target [0:DEPTH-1];
    reg [2:0]  m_voice  [0:DEPTH-1];
    reg [6:0]  m_note   [0:DEPTH-1];
    reg [31:0] m_dur    [0:DEPTH-1];
    reg [ADDR_W:0] wr_ptr, rd_ptr;

    wire w_full  = (wr_ptr[ADDR_W-1:0] == rd_ptr[ADDR_W-1:0]) && (wr_ptr[ADDR_W] != rd_ptr[ADDR_W]);
    wire w_empty = (wr_ptr == rd_ptr);
    assign full  = w_full;
    assign empty = w_empty;

    // first-word fall-through：组合读队首（pop 生效前即为当前队首事件）
    assign o_target_tick   = m_target[rd_ptr[ADDR_W-1:0]];
    assign o_voice_id      = m_voice [rd_ptr[ADDR_W-1:0]];
    assign o_midi_note     = m_note  [rd_ptr[ADDR_W-1:0]];
    assign o_duration_tick = m_dur   [rd_ptr[ADDR_W-1:0]];

    always @(posedge clk) begin
        if (rst || clear) begin
            wr_ptr <= 0; rd_ptr <= 0; last_target <= 0;
        end else begin
            if (push && !w_full) begin
                m_target[wr_ptr[ADDR_W-1:0]] <= target_tick;
                m_voice [wr_ptr[ADDR_W-1:0]] <= voice_id;
                m_note  [wr_ptr[ADDR_W-1:0]] <= midi_note;
                m_dur   [wr_ptr[ADDR_W-1:0]] <= duration_tick;
                last_target <= target_tick + duration_tick;
                wr_ptr <= wr_ptr + 1'b1;
            end
            if (pop && !w_empty) begin
                rd_ptr <= rd_ptr + 1'b1;
            end
        end
    end

endmodule
