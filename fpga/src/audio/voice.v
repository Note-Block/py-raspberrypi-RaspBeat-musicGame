// voice: 单个 Voice。note -> phase_inc ROM -> NCO -> 方波输出。
`timescale 1ns / 1ps
module voice(
    input  wire        clk,
    input  wire        rst,
    input  wire [6:0]  note,     // MIDI note 0~127
    input  wire        enable,
    output wire        out
);
    wire [31:0] inc;
    note_frequency_rom u_rom(.addr(note), .data(inc));
    nco u_nco(.clk(clk), .rst(rst), .phase_inc(inc), .enable(enable), .square(out));
endmodule
