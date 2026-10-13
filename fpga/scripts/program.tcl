# program.tcl: 通过 JTAG 下载 bitstream（开发期推荐）。
# 用法：vivado -mode batch -source fpga/scripts/program.tcl
# 需要 Basys 3 已通过 USB-JTAG 连接并供电。

set proj_dir [file normalize [file dirname [info script]]/..]
set bit_file $proj_dir/vivado/raspbeat.runs/impl_1/top.bit

open_hw_manager
connect_hw_server -allow_non_jtag
open_hw_target
current_hw_device [lindex [get_hw_devices] 0]
refresh_hw_device -update_hw_probes false [lindex [get_hw_devices] 0]
set_property PROGRAM.FILE $bit_file [lindex [get_hw_devices] 0]
program_hw_devices [lindex [get_hw_devices] 0]
if {[catch {program_hw_devices [lindex [get_hw_devices] 0]} err]} {
    puts "PROGRAM FAILED: $err"
    exit 1
}
puts "PROGRAM DONE"
