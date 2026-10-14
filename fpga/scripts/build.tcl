# build.tcl: synthesis -> implementation -> bitstream。
# 用法：vivado -mode batch -source fpga/scripts/build.tcl
# 若工程不存在，先 source create_project.tcl。

set proj_dir [file normalize [file dirname [info script]]/..]
if {![file exists $proj_dir/vivado/raspbeat.xpr]} {
    # create_project 会新建并打开工程，无需再 open_project
    source $proj_dir/scripts/create_project.tcl
} else {
    open_project $proj_dir/vivado/raspbeat.xpr
}

reset_run synth_1
launch_runs synth_1 -jobs 4
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] != "100%"} {
    puts "SYNTHESIS FAILED"; exit 1
}

launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
puts "BUILD DONE. Bitstream: $proj_dir/vivado/raspbeat.runs/impl_1/top.bit"
