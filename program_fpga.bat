@echo off
REM One-click JTAG program (Basys 3 must be connected + powered).
REM If vivado is not on your PATH, set VIVADO_BIN to your vivado.bat full path below.

set "VIVADO_BIN=vivado"
REM set "VIVADO_BIN=C:\Xilinx\Vivado\2023.2\bin\vivado.bat"

cd /d "%~dp0"

echo Programming Basys 3 via JTAG...
"%VIVADO_BIN%" -mode batch -source fpga\scripts\program.tcl
