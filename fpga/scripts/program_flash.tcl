# program_flash.tcl: 固化 bitstream 到板载 SPI Flash（断电保留）。
# 流程：write_cfgmem 生成 bin -> JTAG 间接烧写 Flash -> 校验。
set proj_dir [file normalize [file dirname [info script]]/..]
set bit_file $proj_dir/vivado/raspbeat.runs/impl_1/top.bit
set bin_file $proj_dir/vivado/top.bin

if {![file exists $bit_file]} {
    puts "ERROR: bitstream not found: $bit_file"
    exit 1
}

# 1) 生成 bin（QSPI x4，32Mbit）
write_cfgmem -format bin -interface spix4 -size 32 \
    -loadbit [list up 0x00000000 $bit_file] -force -file $bin_file
if {![file exists $bin_file]} {
    puts "ERROR: write_cfgmem failed"
    exit 1
}
puts "CFGMEM written: $bin_file"

# 2) 连接硬件
open_hw
connect_hw_server
open_hw_target
current_hw_device [lindex [get_hw_devices] 0]
refresh_hw_device -update_hw_probes false [lindex [get_hw_devices] 0]

# 3) 添加配置存储器件（MX25L3273F -> 库内型号 MX25L3233F，同为 32Mbit Macronix QSPI）
set mem_parts [get_cfgmem_parts {mx25l3233f-spi-x1_x2_x4}]
if {[llength $mem_parts] == 0} {
    puts "ERROR: cfgmem part not found"
    exit 1
}
create_hw_cfgmem -hw_device [current_hw_device] -mem_dev [lindex $mem_parts 0]

set cfgmem [get_property PROGRAM.HW_CFGMEM [current_hw_device]]
set_property PROGRAM.BLANK_CHECK 0 $cfgmem
set_property PROGRAM.ERASE 1 $cfgmem
set_property PROGRAM.CFG_PROGRAM 1 $cfgmem
set_property PROGRAM.VERIFY 1 $cfgmem
set_property PROGRAM.FILES [list $bin_file] $cfgmem
set_property PROGRAM.ADDRESS_RANGE {use_file} $cfgmem

puts "Programming SPI Flash (erase + program + verify, may take a few minutes)..."
program_hw_cfgmem -hw_cfgmem $cfgmem
puts "FLASH PROGRAM DONE"
