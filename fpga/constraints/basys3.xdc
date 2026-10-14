## Basys 3 Master XDC（默认建议，以实际板卡版本为准）
## 配置 bank 电压（Basys 3 标准）
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]

## 时钟
set_property -dict {PACKAGE_PIN W5 IOSTANDARD LVCMOS33} [get_ports clk100]
create_clock -period 10.000 -name clk100 [get_ports clk100]

## 位流配置（Basys 3 QSPI Flash 固化，SPI x4）
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 33 [current_design]
set_property BITSTREAM.CONFIG.UNUSEDPIN Pullnone [current_design]

## JA：8 个蜂鸣器输出（Voice1~8）
set_property -dict {PACKAGE_PIN J1 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[0]}]
set_property -dict {PACKAGE_PIN L2 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[1]}]
set_property -dict {PACKAGE_PIN J2 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[2]}]
set_property -dict {PACKAGE_PIN G2 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[3]}]
set_property -dict {PACKAGE_PIN H1 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[4]}]
set_property -dict {PACKAGE_PIN K2 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[5]}]
set_property -dict {PACKAGE_PIN H2 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[6]}]
set_property -dict {PACKAGE_PIN G3 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports {buzzers[7]}]

## JB：K1~K5 输入（内部下拉，共阳键盘按下为 HIGH）
set_property -dict {PACKAGE_PIN A14 IOSTANDARD LVCMOS33 PULLTYPE PULLDOWN} [get_ports {keys_in[0]}]
set_property -dict {PACKAGE_PIN A16 IOSTANDARD LVCMOS33 PULLTYPE PULLDOWN} [get_ports {keys_in[1]}]
set_property -dict {PACKAGE_PIN B15 IOSTANDARD LVCMOS33 PULLTYPE PULLDOWN} [get_ports {keys_in[2]}]
set_property -dict {PACKAGE_PIN B16 IOSTANDARD LVCMOS33 PULLTYPE PULLDOWN} [get_ports {keys_in[3]}]
set_property -dict {PACKAGE_PIN A15 IOSTANDARD LVCMOS33 PULLTYPE PULLDOWN} [get_ports {keys_in[4]}]

## LED15~LED11：K1~K5 按下指示（高电平点亮）
set_property -dict {PACKAGE_PIN L1 IOSTANDARD LVCMOS33} [get_ports {leds[0]}]
set_property -dict {PACKAGE_PIN P1 IOSTANDARD LVCMOS33} [get_ports {leds[1]}]
set_property -dict {PACKAGE_PIN N3 IOSTANDARD LVCMOS33} [get_ports {leds[2]}]
set_property -dict {PACKAGE_PIN P3 IOSTANDARD LVCMOS33} [get_ports {leds[3]}]
set_property -dict {PACKAGE_PIN U3 IOSTANDARD LVCMOS33} [get_ports {leds[4]}]

## JC：Pi <-> FPGA SPI（Mode 0，输入加上拉/下拉防止悬空）
set_property -dict {PACKAGE_PIN K17 IOSTANDARD LVCMOS33 PULLTYPE PULLDOWN} [get_ports spi_sclk]
set_property -dict {PACKAGE_PIN M18 IOSTANDARD LVCMOS33 PULLTYPE PULLDOWN} [get_ports spi_mosi]
set_property -dict {PACKAGE_PIN N17 IOSTANDARD LVCMOS33} [get_ports spi_miso]
set_property -dict {PACKAGE_PIN P18 IOSTANDARD LVCMOS33 PULLTYPE PULLUP} [get_ports spi_cs]
