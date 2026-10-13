# create_project.tcl: 创建 Vivado 工程并添加源文件。
# 用法：vivado -mode batch -source fpga/scripts/create_project.tcl

set proj_name "raspbeat"
set proj_dir  [file normalize [file dirname [info script]]/..]
set part      "xc7a35tcpg236-1"

create_project $proj_name $proj_dir/vivado -part $part -force

# 添加 RTL
add_files -norecurse [glob $proj_dir/src/clock/*.v]
add_files -norecurse [glob $proj_dir/src/time/*.v]
add_files -norecurse [glob $proj_dir/src/spi/*.v]
add_files -norecurse [glob $proj_dir/src/protocol/*.v]
add_files -norecurse [glob $proj_dir/src/input/*.v]
add_files -norecurse [glob $proj_dir/src/audio/*.v]
add_files -norecurse $proj_dir/src/top.v

# 添加约束
add_files -fileset constrs_1 $proj_dir/constraints/basys3.xdc

# 添加仿真文件
add_files -fileset sim_1 -norecurse [glob $proj_dir/tests/tb_*.v]

set_property top top [current_fileset]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
