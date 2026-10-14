# gen_bin.tcl: 仅生成 SPI Flash 固化用 bin（不烧写）。
# 用法：vivado -mode batch -source fpga/scripts/gen_bin.tcl
set proj_dir [file normalize [file dirname [info script]]/..]
set bit_file $proj_dir/vivado/raspbeat.runs/impl_1/top.bit
set bin_file $proj_dir/vivado/top.bin

if {![file exists $bit_file]} {
    puts "ERROR: bitstream not found: $bit_file"
    exit 1
}

# 生成 bin（QSPI x4，32Mbit）
write_cfgmem -format bin -interface spix4 -size 32 \
    -loadbit [list up 0x00000000 $bit_file] -force -file $bin_file
if {![file exists $bin_file]} {
    puts "ERROR: write_cfgmem failed"
    exit 1
}
puts "BIN WRITTEN: $bin_file"
