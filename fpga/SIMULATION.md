# FPGA 仿真完全指南（新手向）

> 面向对象：第一次做 FPGA 仿真、要在论文里交「仿真验证」材料的人。
> 覆盖：仿真是什么、本项目的 9 个测试台、两种跑法（命令行 / Vivado GUI）、
> 波形怎么读、常见报错、论文截图怎么来。
>
> 环境：Vivado 2026.1（xsim）。实测时间：全套 9 个测试台约 1 分钟。

---

## 0. 先做这一件事

在仓库根目录执行：

```powershell
.\fpga\scripts\run_sim.ps1
```

看到最后一行 `全部通过` 就说明 FPGA 逻辑是对的。耗时约 1 分钟；输出长这样：

```
================ 汇总 ================

Test               Result                                        Sec
----               ------                                        ---
tb_audio_scheduler PASS                                          3.2
tb_crc16           PASS: crc=29b1                                3.2
tb_demo_top        SIM PASS   (errors=0)                        10.9
tb_game_timer      PASS                                          3.1
tb_input           PASS  (down=1 up=1)                           3.1
tb_nco             PASS                                          3.2
tb_top_audio       PASS  (Voice1 已起振，toggle=9)                8.9
tb_top_input       PASS  (收到 10 条 INPUT_EVENT，5 键 DOWN/UP 全部正确)  7.4
tb_top_pause       PASS                                          24.0
```

然后再按第 5 节去 Vivado 里看波形、截图。**先用脚本拿结论，再用 GUI 看细节**
——这样不会在 GUI 里因为顶层选错、编码乱码而卡住。

---

## 1. 三个必须先建立的概念

### 1.1 仿真 ≠ 综合 ≠ 上板

| 阶段 | 做什么 | 产物 | 耗时 |
|---|---|---|---|
| **行为仿真**（本指南） | 用一个「假的主机」给设计喂波形，看逻辑对不对 | 控制台输出 + 波形图 | 秒级 |
| 综合 Synthesis | 把 Verilog 变成 FPGA 里的查找表/触发器 | `.dcp` | 分钟级 |
| 实现 Implementation | 布局布线、算时序 | `.bit` / `.bin` | 分钟级 |
| 上板 | 把 bit 烧进 Basys 3，插线，真机跑 | — | — |

**关键差别**：仿真里时间是「假」的——仿真器可以在 11 秒内跑完 102 ms 的真实时间，
而且想看哪个信号就看哪个（真实板子上只能用 LED/示波器猜）。

### 1.2 testbench（测试台）是什么

testbench 就是一个**没有端口**的 `module`（因为它没有东西连到外面，它自己就是最外层）。
它在里面做三件事：

1. **实例化被测设计**（DUT）：`top u_top(.clk100(clk100), ...)`
2. **产生激励**：产生时钟、复位、SPI 波形、按键电平
3. **检查结果**：`if (...) $display("FAIL")`，最后 `$finish`

本项目的测试台都带**自检**：每步打印 `PASS/FAIL`，最后打印 `SIM PASS` 或 `SIM FAIL`。
所以判断标准不是"看波形像不像"，而是**看有没有 SIM PASS**。

### 1.3 时间与时间尺度（最容易搞错的地方）

```verilog
`timescale 1ns / 1ps        // 时间单位 1ns，精度 1ps
```

| 量 | 数值 | 换算 |
|---|---|---|
| 主时钟 `clk100` | 100 MHz | 周期 10 ns → `always #5 clk100 = ~clk100;` |
| 1 个 game tick | 100 μs | 100 000 ns，对应 10 000 个时钟周期 |
| 消抖时间 | 5 ms | 50 个 tick（`debounce #(.N(50))`） |
| SPI 时钟（测试台激励） | 半周期 1 μs | 500 kHz，一个字节 24 μs |

> **踩坑提醒**：写 `#150000` 你以为是 150 ms，其实是 **150 μs**（因为单位是 ns）。
> 本项目旧的 `tb_demo_top` 就犯了这个错，导致"等 150 ms"实际只等了 0.15 ms，
> NOTE 根本没到期，仿真却看起来"跑完了"。新版本已修正。

---

## 2. 文件地图

### 2.1 设计源（`fpga/src/`，20 个 .v，**建vivado工程时全部加入**）

```
top.v                          顶层：接线 + 各模块实例化
clock/clock_gen.v              内部复位（1024 周期）+ 时钟
time/system_timer.v            System Time + 每 100us 的 tick_pulse
time/game_timer.v              Game Time（start/pause/resume/stop）
input/input_sync.v             按键两级同步
input/debounce.v               消抖（50 tick = 5ms）
input/edge_detector.v          上/下边沿 → 单周期脉冲
input/input_event_fifo.v       输入事件队列
protocol/packet_parser.v       SPI 报文解析（MAGIC/LEN/CRC）
protocol/packet_builder.v      PONG / TIME_STATUS / INPUT_EVENT 组包
protocol/crc16.v               CRC-16/CCITT-FALSE
spi/spi_slave.v                SPI Mode 0 从机
spi/rx_fifo.v / tx_fifo.v      收发 FIFO（深度 256）
audio/audio_event_fifo.v       音频事件队列
audio/audio_scheduler.v        按 game_tick 调度发声起止
audio/voice_bank.v             8 声部分配
audio/voice.v / nco.v          方波 NCO
audio/note_frequency_rom.v     MIDI 音高 → 相位增量
```

> `fpga/src/` 里**不允许再放 tb 文件**。历史调试用的 4 个旧测试台已经移到
> `fpga/tests/legacy/`，它们不参与一键仿真，也不要加进 Vivado 工程。

### 2.2 仿真源（`fpga/tests/`，9 个 tb）

| 测试台 | 测什么 | 仿真时长 | 实测耗时 | 通过标志 |
|---|---|---|---|---|
| `tb_crc16` | CRC-16/CCITT-FALSE 标准向量 | 220 ns | 3 s | `PASS: crc=29b1` |
| `tb_nco` | NCO 相位累加与方波输出 | 微秒级 | 3 s | `PASS` |
| `tb_game_timer` | start/pause/resume/stop 四种状态 | 微秒级 | 3 s | `PASS` |
| `tb_audio_scheduler` | 同一 voice「先停后启」、目标时刻对齐 | 微秒级 | 3 s | `PASS` |
| `tb_input` | 消抖 + 边沿：一次按下只出 1 个 DOWN | 1.3 ms | 3 s | `PASS (down=1 up=1)` |
| `tb_top_audio` | 顶层：START + AUDIO_NOTE → 蜂鸣器起振 | ~110 ms | 9 s | `PASS (Voice1 已起振...)` |
| `tb_top_input` | 顶层：K1~K5 各按一次 → 10 条 INPUT_EVENT | ~90 ms | 7 s | `PASS (收到 10 条...)` |
| `tb_top_pause` | 顶层：PAUSE 停声 + 冻结，RESUME 复声，重玩不卡死 | ~350 ms | 24 s | `PASS` |
| **`tb_demo_top`** | **全链路 10 步（论文主线，见第 5 节）** | **102 ms** | **11 s** | **`SIM PASS (errors=0)`** |

`tb_demo_top` 是**最重要**的一个：SPI 握手 → 启表 → 发声 → 按键 → 暂停/恢复 → 停止，
一条龙走完，论文的第 5 章就用它。

---

## 3. 方式 A：命令行一键跑（推荐）

### 3.1 基本用法

```powershell
cd <仓库根目录>

.\fpga\scripts\run_sim.ps1                  # 跑全部 9 个
.\fpga\scripts\run_sim.ps1 tb_demo_top      # 只跑一个
.\fpga\scripts\run_sim.ps1 tb_demo_top -KeepWork   # 保留中间文件（看详细日志）
```

双击 `fpga\scripts\run_sim.bat` 效果相同（给不习惯命令行的人）。

### 3.2 脚本做了什么

```
xvlog  → 编译 20 个设计源 + 9 个 tb 到同一个库
xelab  → 为每个 tb 生成一个仿真快照（snapshot）
xsim   → 逐个 run -all，抓 PASS/FAIL，打印汇总
```

中间产物放在 `%TEMP%\raspbeat_sim`（跑完自动删），**不会污染仓库**。

### 3.3 找不到 Vivado 怎么办

脚本按这个顺序找 `xvlog`：

1. `-VivadoBin "D:\Xilinx\2026.1\Vivado\bin"` 参数
2. `VIVADO_BIN` 环境变量
3. `PATH` 里的 `xvlog`
4. 自动扫 `D:\Xilinx`、`C:\Xilinx`、`E:\Xilinx`、`F:\Xilinx` 下的 `*\Vivado\bin`

都不行就报错提示。这时手动设一次环境变量即可：

```powershell
$env:VIVADO_BIN = "D:\Xilinx\2026.1\Vivado\bin"
```

### 3.4 万一失败

脚本会打印带 `ERROR` 的行。常见原因见第 6 节。

---

## 4. 方式 B：在 Vivado GUI 里跑（看波形用）

### 4.1 工程准备

1. **Create Project** → 器件选 `xc7a35tcpg236-1`（Basys 3 / XC7A35T）。
2. **Add Sources → Add or create design sources**：把 `fpga/src` 下**全部 20 个 .v**
   加入（`top.v` 与 6 个子目录里的文件都要，缺一个就会报 `module xxx not found`）。
3. **Add Sources → Add or create simulation sources**：把 `fpga/tests/` 下的
   `tb_*.v` 加入（`legacy/` 不要加）。
4. 约束文件 `fpga/constraints/basys3.xdc` 可加可不加（仿真用不到，生成位流才用）。

> 判断有没有加错：Sources 面板里设计源应该是 20 个文件，Simulation Sources
> 下应该是 9 个文件。

### 4.2 指定仿真顶层（**最容易出错的一步**）

一个工程里有很多 tb，Vivado 只会跑其中一个。两种方式指定：

- 方式一：Sources 面板 → Simulation Sources → 右键 `tb_demo_top` → **Set as Top**
- 方式二：Flow Navigator → SIMULATION → **Simulation Settings** →
  `Simulation` 页 → `Simulation top module name` 填 `tb_demo_top`

如果不指定，Vivado 可能挑到别的 tb（比如 `tb_crc16`），你会以为"仿真没反应"，
其实是跑了另一个只耗时 220 ns 的测试台。

### 4.3 开始仿真

Flow Navigator → SIMULATION → **Run Simulation → Run Behavioral Simulation**

第一次会先编译再 elaborate，约 1~2 分钟；之后改 tb 再跑只需几秒。

- 仿真自动停不下来？不会。本项目每个 tb 都有 `$finish`，
  `tb_demo_top` 还有 300 ms 看门狗（超时会打印 `SIM TIMEOUT`）。
- 想重跑：工具栏的 **Restart** 按钮（回到 0 时刻）→ **Run All**。

### 4.4 看结论：Tcl Console

`tb_demo_top` 跑完，Tcl Console（Simulation 窗口下方）会输出：

```
==============================================================
  RaspBeat FPGA 全链路仿真  (tb_demo_top)
==============================================================
[STEP  1] PING / PONG ............ PASS
          CRC 正确 (7cf7)
[STEP  2] PREPARE_GAME ........... PASS (清队列 / 停声)
[STEP  3] START / TIME_REQ ....... PASS (game_tick=23，期望约 20)
          CRC 正确 (70d7)
[STEP  4] AUDIO_NOTE x3 .......... PASS (方波翻转 v0=45 v1=37 v2=20)
[STEP  5] K1 -> INPUT_EVENT ...... PASS (key=K1 DOWN, game_tick=604)
          CRC 正确 (8f12)
[STEP  6] K1 抬起 -> INPUT_EVENT .. PASS (UP)
[STEP  7] PAUSE 立即停声 ......... PASS
[STEP  8] PAUSE 计时冻结 ......... PASS (game_tick 保持 743)
[STEP  9] RESUME 复声 ............. PASS (翻转=17)
[STEP 10] STOP_GAME ............... PASS
==============================================================
  SIM PASS   (errors=0)
==============================================================
```

> **中文字体乱码？** Vivado 的 Tcl Console 对 UTF-8 支持不完美，
> 个别版本会把中文显示成方块/乱码。两个办法：
> ① 用第 3 节的 `run_sim.ps1`（终端编码正确）；
> ② 看 `%TEMP%\raspbeat_sim\xsim_tb_demo_top.log`（用 VS Code 打开，编码选 UTF-8）。
> 结论只取决于 `PASS` / `SIM PASS` 这些英文单词，不受乱码影响。

### 4.5 看波形：三步

1. **Scope 面板**（左侧）：展开 `tb_demo_top` → `u_top` → 各子模块
   （`u_game`、`u_af`、`u_sched`、`u_ievf`、`u_vb` …）
2. 点中某个模块，**Objects 面板**会列出它的信号；选中 → 右键 **Add to Wave Window**
   （或直接拖进波形窗口）
3. **Waveform 窗口**：按 `F6`（Zoom Fit）看全貌，用 `Shift+滚轮` 缩放，
   点工具栏的黄色标记（Marker）拖到跳变处量时间

小技巧：

- 选中信号按 `Ctrl+E` 可以改显示进制（`game_tick` 改成 Unsigned Decimal 更好读）
- 信号太多时用 Scope 面板的搜索框过滤
- 想看某个时刻的值：把 marker 拖过去，Objects 面板会显示该时刻的值
- 波形窗口下方的 `Name` 列可以改别名，截图更清楚

---

## 5. 波形怎么读：以 `tb_demo_top` 为例

### 5.1 时间线（实测值）

| 时刻 | 发生了什么 | 该看什么 |
|---|---|---|
| 0 ~ 30 μs | 内部复位（1024 个时钟周期） | `u_top.rst` 由 1 → 0 |
| ~350 μs | STEP 1：发 PING，读回 PONG | `spi_cs` 拉低一次；`spi_miso` 上出现 `52 50 01 02 ... F7 7C` |
| ~360 μs | STEP 2：PREPARE_GAME | `u_af.empty` = 1，`buzzers` 全 0 |
| ~2.4 ms | STEP 3：START_GAME 后 2 ms 查时间 | `u_game.game_tick` 开始递增；TIME_STATUS 回 `game_tick ≈ 23` |
| ~2.5 ~ 52 ms | STEP 4：三条 NOTE（target = 0 / 200 / 400 tick） | `u_sched.start_pulse` 出现 3 次；`buzzers[0..2]` 依次出现方波 |
| ~60 ms | STEP 5：K1 按下 8 ms | `keys_in[0]` 拉高 → 5 ms 后 `leds[0]` 亮 → MISO 出现 INPUT_EVENT |
| ~68 ms | STEP 6：K1 抬起 | 第二条 INPUT_EVENT（type=2 UP） |
| ~74 ms | STEP 7/8：PAUSE | `u_game.game_tick` **冻结在 743**；`buzzers` 立刻全 0 |
| ~84 ms | STEP 9：RESUME + 新 NOTE | `game_tick` 从 743 继续；`buzzers[3]` 起振 |
| ~102 ms | STEP 10：STOP | `u_game.running` = 0，`game_tick` 归 0，`$finish` |

### 5.2 建议加入波形的信号

| 信号路径 | 含义 | 观察要点 |
|---|---|---|
| `tb_demo_top/clk100` | 100 MHz 主时钟 | 半周期 5 ns |
| `tb_demo_top/spi_cs` | SPI 片选 | 每次事务一个低脉冲 |
| `tb_demo_top/spi_sclk` | SPI 时钟 | 上升沿采样 MOSI |
| `tb_demo_top/spi_mosi` | 主机→FPGA | 报文头以 `0x52 0x50` 开头 |
| `tb_demo_top/spi_miso` | FPGA→主机 | 响应报文（PONG/TIME_STATUS/INPUT_EVENT） |
| `tb_demo_top/buzzers[7:0]` | 8 路方波输出 | 起振/停止时刻与频率 |
| `tb_demo_top/leds[4:0]` | 按键指示 | K1 按下期间亮 |
| `tb_demo_top/keys_in[4:0]` | 按键输入 | 上/下边沿 |
| `tb_demo_top/u_top/u_game/game_tick` | 游戏时间戳 | 每 100 μs +1；PAUSE 冻结；STOP 归零 |
| `tb_demo_top/u_top/u_game/running` | 计时器运行标志 | start/resume 置 1，pause/stop 清 0 |
| `tb_demo_top/u_top/u_af/empty` | 音频事件 FIFO 空标志 | 收到 NOTE 变 0，被调度取走后回 1 |
| `tb_demo_top/u_top/u_sched/start_pulse` | 发声启动脉冲 | 每个 NOTE 到期出现一次 |
| `tb_demo_top/u_top/u_sched/stop_pulse` | 发声停止脉冲 | 时长结束后出现 |
| `tb_demo_top/u_top/parser_diag` | 解析诊断 | `0xAA` 空闲 / `0x50` 收到有效包 / `0xE0\|err` 出错 |

### 5.3 五个可以自己动手验证的练习

1. **量 tick 周期**：把两个 marker 分别放在 `game_tick` 的相邻两次变化上，
   差值应为 **100 μs**（波形窗口会显示 `Δ = 100000 ns`）。
2. **量方波频率**：在 `buzzers[0]` 上量一个完整周期。NOTE A 是 MIDI 69（A4 = 440 Hz），
   `f = 440 Hz` → 周期 ≈ **2.27 ms**。
3. **验证消抖**：把 `keys_in[0]` 的上升沿和 `leds[0]` 的上升沿对比，
   二者应相差 **5 ms**（50 个 tick）。
4. **验证暂停冻结**：在 `u_game/game_tick` 上找到 PAUSE 之后的平台段，
   拉到 `u_game/running` 的下降沿处，确认它不再变化。
5. **验证「先停后启」**：在 `u_sched/stop_pulse` 和 `start_pulse` 相邻处放大，
   若两个 NOTE 落在同一个 voice 上，会看到 stop 紧接 start。

---

## 6. 常见报错速查

| 现象 | 原因 | 解决 |
|---|---|---|
| `ERROR: [VRFC 10-3642] port 'pkt' must not be declared to be an array` | `.v` 文件里用了 SystemVerilog 的数组端口 | 已修复：tb 改成纯 Verilog-2001（报文放模块级 `rom` 数组，按偏移发送） |
| `ERROR: [VRFC 10-8549] SystemVerilog 2017 keyword 'sequence' used in incorrect context` | 用 `xvlog -sv` 编了设计源（`top.v` 里有个信号叫 `sequence`，在 SV 里是关键字） | **不要加 `-sv`**。设计源用默认 Verilog 模式编译；只有需要 SV 时才改信号名 |
| `module top not found` / `module xxx not found` | 设计源没加全 | `fpga/src` **递归**全部加入（20 个 .v） |
| 仿真跑起来但立刻结束、什么都没打印 | 仿真顶层选错了（跑到 `tb_crc16` 之类） | Simulation Settings 里把 `Simulation top module name` 设为 `tb_demo_top` |
| 仿真一直跑不停 | tb 没有 `$finish` 或流程卡在等待 | 本项目 tb 都有 `$finish`；`tb_demo_top` 还有 300 ms 看门狗 |
| 波形全是 X（红线） | 复位没释放 / 时钟没接 | 检查 `clk100` 是否有跳变、`rst` 是否已变 0 |
| 读到 `MISODAT` 全是 `AA` | tx_fifo 已空（`0xAA` 是诊断字节，表示"没数据"） | 正常现象；说明响应还没生成或已被读走 |
| Tcl Console 中文乱码 | Vivado 控制台编码问题 | 用 `run_sim.ps1`，或看 `%TEMP%\raspbeat_sim\xsim_*.log` |
| `Failed to open handle xvlog.log` | 工作目录不可写 | 换到可写目录（`run_sim.ps1` 自动用 `%TEMP%`） |
| 仿真慢得离谱 | 等待时间写大了（比如真等 300 ms 的 NOTE） | 本项目的 tb 已把 target 从 2000/4000 tick 降到 200/400 tick，仿真 102 ms 只需 11 秒 |

---

## 7. 论文里要的仿真材料怎么来

| 论文图 | 内容 | 操作 |
|---|---|---|
| 计时器暂停/恢复 | `game_tick` 冻结再续走 | `tb_demo_top` 波形，放大 STEP 7~9 段 |
| 按键消抖 | 毛刺输入 → 稳定电平 | `tb_input` 波形，放大按下段 |
| 音频调度 | start/stop 脉冲与 target 对齐 | `tb_demo_top` STEP 4 段，或 `tb_audio_scheduler` |
| 发声单元 | NCO 方波一个周期 | `tb_demo_top` 的 `buzzers[0]`，量 2.27 ms |
| SPI 事务 | CS/SCLK/MOSI/MISO | `tb_demo_top` STEP 1 段，放大一次完整事务 |
| 全链路总览 | 10 步全过程 | `tb_demo_top` 整段波形（Zoom Fit） |
| 仿真结果报告 | 10 步 PASS + `SIM PASS` | 截 Tcl Console（或用 `run_sim.ps1` 的汇总表） |
| 资源利用率 | 综合/实现后的 Report Utilization | 与仿真无关，在 Implementation 后截 |

**截图规范建议**：波形背景白色、网格浅灰；信号名清晰可见；关键跳变用黄色 marker；
图片横版，插入论文后宽度与页心同宽；图题在图下方、楷体五号居中。

---

## 8. 自己改测试台时必须遵守的规则

1. **只写 Verilog-2001**。不要用：
   - 数组端口：`task foo(input [7:0] buf [0:15]);` ❌
   - `task` 的数组参数、`interface`、`logic`、`always_ff`、`$sformatf` ❌
   - 变量名不要用 SV 关键字（`sequence`、`property`、`buf`、`checker` …）
   需要"传数组"时，用**模块级数组 + 偏移**（见 `tb_demo_top` 的 `rom[]` 与
   `send_rom(base, nbytes)`）。
2. **每个测试台都要自检并 `$finish`**：打印 `PASS` / `FAILED: n error(s)`，
   否则一键脚本无法判断。
3. **给长流程加看门狗**：
   ```verilog
   initial begin
       #300000000;                 // 300 ms 上限
       $display("SIM TIMEOUT");
       $finish;
   end
   ```
4. **SPI 主机时序**（Mode 0）：MOSI 先变 → `#1000` → `sclk=1` → 等 200 ns 再采
   MISO → `sclk=0`。见 `tb_demo_top` 的 `sbit` / `drain_bytes`。
5. **读响应要"扫描 MAGIC"而不是猜偏移**：`spi_slave` 每个 CS 事务会多 pop 1 个
   tx 字节（CS 下降沿 pop 一次，之后每 8 个 SCLK 下降沿再 pop 一个），跨事务会错位；
   真实驱动 `SpiFpgaLink._extract_packets()` 也是扫描 `52 50` 恢复的。
6. **一个事件一次事务**：产生事件后立刻读走，别攒着。tx_fifo 深 256 字节，
   两条 INPUT_EVENT（28×2=56）虽放得下，但跨事务错位会把帧切坏。
7. **报文里的 CRC 不要手算**。用协议层生成：

   ```bash
   python -c "import sys,struct; sys.path.insert(0,'src'); import hardware.fpga_protocol as P; print(P.encode_packet(P.AUDIO_NOTE,0,8,struct.pack('<IBBI',0,0,69,5000)).hex(' '))"
   ```

   输出就是可以直接抄进 `rom[]` 的字节序列。

---

## 附录 A：协议报文格式

```
MAGIC(2) VERSION(1) TYPE(1) FLAGS(1) LENGTH(2 LE) SEQUENCE(4 LE) PAYLOAD CRC16(2 LE)
  ↑ CRC 覆盖 VERSION..PAYLOAD，不含 MAGIC
```

| TYPE | 名称 | LEN | 方向 |
|---|---|---|---|
| `0x01` | PING | 0 | Pi → FPGA |
| `0x02` | PONG | 0 | FPGA → Pi |
| `0x06` | PREPARE_GAME | 0 | Pi → FPGA |
| `0x07` | START_GAME | 0 | Pi → FPGA |
| `0x08` | PAUSE_GAME | 0 | Pi → FPGA |
| `0x09` | RESUME_GAME | 0 | Pi → FPGA |
| `0x0A` | STOP_GAME | 0 | Pi → FPGA |
| `0x0B` | AUDIO_NOTE | 10 | Pi → FPGA |
| `0x0F` | TIME_REQ | 0 | Pi → FPGA |
| `0x10` | TIME_STATUS | 8 | FPGA → Pi |
| `0x11` | INPUT_EVENT | 14 | FPGA → Pi |

`AUDIO_NOTE` payload = `target(4 LE) voice(1) note(1) duration(4 LE)`，单位都是 tick。

`INPUT_EVENT` payload = `key(1) type(1) game_tick(4 LE) system_tick(4 LE) event_seq(4 LE)`，
`key` 1~5 对应 K1~K5，`type` 1=DOWN、2=UP。

## 附录 B：本指南用到的命令速查

```powershell
# 跑全部仿真（推荐）
.\fpga\scripts\run_sim.ps1

# 只跑全链路演示（论文主线）
.\fpga\scripts\run_sim.ps1 tb_demo_top

# 保留中间日志
.\fpga\scripts\run_sim.ps1 tb_demo_top -KeepWork

# 指定 Vivado 位置
.\fpga\scripts\run_sim.ps1 -VivadoBin "D:\Xilinx\2026.1\Vivado\bin"

# 手工三步（想自己控制时）
xvlog  <20 个设计源> <tb 文件>
xelab  tb_demo_top -s demo --debug typical
xsim   demo -R
```
