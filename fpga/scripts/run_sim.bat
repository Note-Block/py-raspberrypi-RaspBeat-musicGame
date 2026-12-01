@echo off
rem Run FPGA simulation (calls run_sim.ps1 next to this file)
rem   run_sim.bat                  run all testbenches
rem   run_sim.bat tb_demo_top      run a single testbench
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_sim.ps1" %*
endlocal
