// note_frequency_rom: MIDI note 0~127 -> 32bit NCO phase increment @100MHz。
// 内容由 tools/gen_note_rom.py 生成到 note_phase_inc.mem。
// phase_inc = 2^32 * f_note / 100e6
`timescale 1ns / 1ps
module note_frequency_rom(
    input  wire [6:0]  addr,
    output reg  [31:0] data
);
    reg [31:0] mem [0:127];
    initial begin
        $readmemh("note_phase_inc.mem", mem);
    end
    always @(*) data = mem[addr];
endmodule
