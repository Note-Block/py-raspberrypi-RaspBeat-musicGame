@echo off
REM One-click build: gen ROM -> create project -> synthesis -> implementation -> bitstream
REM If vivado is not on your PATH, set VIVADO_BIN to your vivado.bat full path below.

set "VIVADO_BIN=vivado"
REM set "VIVADO_BIN=C:\Xilinx\Vivado\2023.2\bin\vivado.bat"

cd /d "%~dp0"

echo [1/2] Generating NCO lookup table...
python tools\gen_note_rom.py
if errorlevel 1 (
    echo ERROR: gen_note_rom.py failed
    exit /b 1
)

echo [2/2] Building project (synthesis + implementation + bitstream)...
"%VIVADO_BIN%" -mode batch -source fpga\scripts\build.tcl
if errorlevel 1 (
    echo ERROR: build failed
    exit /b 1
)

echo.
echo DONE. Bitstream: fpga\vivado\raspbeat.runs\impl_1\top.bit
