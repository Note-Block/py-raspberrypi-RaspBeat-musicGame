// voice_bank: 8 个独立 Voice。start/stop 脉冲接口；Pi 已完成 Voice 分配。
`timescale 1ns / 1ps
module voice_bank(
    input  wire        clk,
    input  wire        rst,
    input  wire        start_pulse,
    input  wire [2:0]  start_id,
    input  wire [6:0]  start_note,
    input  wire        stop_pulse,
    input  wire [2:0]  stop_id,
    input  wire        stop_all,
    output wire [7:0]  out            // out[0]=Voice1 ... out[7]=Voice8
);
    reg [6:0] notes [0:7];
    reg [7:0] enable;
    integer i;

    genvar g;
    generate
        for (g = 0; g < 8; g = g + 1) begin : gen_voice
            voice u_voice(.clk(clk), .rst(rst), .note(notes[g]), .enable(enable[g]), .out(out[g]));
        end
    endgenerate

    always @(posedge clk) begin
        if (rst) begin
            for (i = 0; i < 8; i = i + 1) begin
                notes[i] <= 7'd0;
                enable[i] <= 1'b0;
            end
        end else begin
            if (stop_all) begin
                for (i = 0; i < 8; i = i + 1) enable[i] <= 1'b0;
            end else begin
                // 先 stop 后 start：同一 voice 在同 tick 的 stop+start，
                // 后执行的 start 使 enable 最终为 1，避免短音符被 stop 覆盖而丢失
                if (stop_pulse) begin
                    enable[stop_id] <= 1'b0;
                end
                if (start_pulse) begin
                    notes[start_id] <= start_note;
                    enable[start_id] <= 1'b1;
                end
            end
        end
    end
endmodule
