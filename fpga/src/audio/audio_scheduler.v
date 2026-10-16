// audio_scheduler: 从 AudioEvent FIFO 取事件，比较 Game Time，
// 到 target 启动 voice，到 target+duration 关闭 voice。
// 不决定 Voice 分配（Pi 已完成）；pause 时 game_tick 不推进，自动冻结。
`timescale 1ns / 1ps
module audio_scheduler(
    input  wire        clk,
    input  wire        rst,
    input  wire [31:0] game_tick,
    // audio event fifo（front）
    input  wire        fifo_empty,
    input  wire [31:0] ev_target,
    input  wire [2:0]  ev_voice,
    input  wire [6:0]  ev_note,
    input  wire [31:0] ev_dur,
    output reg         fifo_pop,
    // voice bank
    output reg         start_pulse,
    output reg  [2:0]  start_id,
    output reg  [6:0]  start_note,
    output reg         stop_pulse,
    output reg  [2:0]  stop_id,
    output reg         stop_all,
    input  wire        ctrl_stop_all   // STOP_GAME
);
    reg [31:0] stop_time [0:7];
    reg [7:0]  stop_pending;
    integer i;
    reg stop_done;

    always @(posedge clk) begin
        if (rst) begin
            fifo_pop   <= 1'b0;
            start_pulse<= 1'b0; start_id <= 0; start_note <= 0;
            stop_pulse <= 1'b0; stop_id <= 0;
            stop_all   <= 1'b0;
            stop_pending <= 8'b0;
        end else begin
            fifo_pop    <= 1'b0;
            start_pulse <= 1'b0;
            stop_pulse  <= 1'b0;
            stop_all    <= 1'b0;

            if (ctrl_stop_all) begin
                stop_all    <= 1'b1;
                stop_pending<= 8'b0;
            end else begin
                // 1) 先关闭到期 voice（每周期至多一个；用 stop_done 保证只处理第一个到期，
                //    其余保持 stop_pending 下周期再处理）
                stop_done = 1'b0;
                for (i = 0; i < 8; i = i + 1) begin
                    if (!stop_done && stop_pending[i] && game_tick >= stop_time[i]) begin
                        stop_pulse <= 1'b1;
                        stop_id <= i[2:0];
                        stop_pending[i] <= 1'b0;
                        stop_done = 1'b1;
                    end
                end
                // 2) 再触发队首事件（先 stop 后 start，避免同 voice 短音符 stop/start 冲突）
                if (!fifo_empty && game_tick >= ev_target && !fifo_pop) begin
                    fifo_pop    <= 1'b1;
                    start_pulse <= 1'b1;
                    start_id    <= ev_voice;
                    start_note  <= ev_note;
                    stop_time[ev_voice] <= ev_target + ev_dur;
                    stop_pending[ev_voice] <= 1'b1;
                end
            end
        end
    end
endmodule
