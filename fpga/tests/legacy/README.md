# legacy：历史调试测试台

这些是开发早期用的临时探针（观察 `packet_builder` 生成的字节流、SPI 时序、
`tx_fifo` 指针变化），**只留档**：

- 不参与 `fpga/scripts/run_sim.ps1` 的一键仿真（脚本只扫 `fpga/tests/*.v`）；
- **不要**加入 Vivado 工程的 Simulation Sources；
- 功能已被 `tb_demo_top` / `tb_top_input` 覆盖。

| 文件 | 当时的用途 |
|---|---|
| `tb_builder.v` / `tb_builder2.v` | 单独仿真 `packet_builder`，看 PONG 的逐字节输出 |
| `tb_spi.v` / `tb_spi2.v` | 仿真 `spi_slave` + `tx_fifo`，观察 `rd_ptr`/`wr_ptr` 与 MISO 位流 |
