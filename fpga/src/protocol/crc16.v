// crc16: CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflect, xorout 0)。
// 逐字节计算：valid 拉高一次处理一个字节；init 复位 CRC 到 0xFFFF。
// 必须与 Python fpga_protocol.crc16_ccitt_false 完全一致。
`timescale 1ns / 1ps
module crc16(
    input  wire        clk,
    input  wire        rst,
    input  wire        init,
    input  wire [7:0]  data,
    input  wire        valid,
    output reg  [15:0] crc
);
    integer i;
    reg [15:0] c;

    always @(posedge clk) begin
        if (rst || init) begin
            crc <= 16'hFFFF;
        end else if (valid) begin
            c = crc ^ {data, 8'h00};
            for (i = 0; i < 8; i = i + 1) begin
                if (c[15]) c = (c << 1) ^ 16'h1021;
                else       c = c << 1;
            end
            crc <= c;
        end
    end
endmodule
