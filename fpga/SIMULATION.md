# FPGA 仿真完全指南（含论文每一张图怎么截）

> 面向：第一次做 FPGA 仿真、要交「仿真验证」材料的人。
> 环境：Vivado 2026.1（xsim）+ Windows。全套 9 个测试台实跑约 100 秒。

---

## 0. 一分钟上手

在仓库根目录：

```powershell
.\fpga\scripts\run_sim.ps1      # 全部 9 个测试台，最后打印汇总表
```

看到 `全部通过` 就说明 RTL 没有问题。输出示例（实测）：

```
Test               Result                                        Sec
tb_audio_scheduler PASS                                          3.4
tb_crc16           PASS: crc=29b1                                3.1
tb_demo_top        SIM PASS   (errors=0)                        44.8
tb_game_timer      PASS                                          3.3
tb_input           PASS  (按下/释放各 1 次边沿，短脉冲被抑制)         3.6
tb_nco             PASS                                          3.3
tb_top_audio       PASS  (Voice1 已起振，toggle=9)                8.9
tb_top_input       PASS  (收到 10 条 INPUT_EVENT，5 键 DOWN/UP 全部正确)  7.4
tb_top_pause       PASS                                         24.4
全部通过
```

**先用脚本确认逻辑正确，再去 GUI 里截图**——这样不会因为顶层选错、编码乱码而卡住。

---

## 1. 三个必须先建立的概念

### 1.1 仿真 ≠ 综合 ≠ 上板

| 阶段 | 做什么 | 产物 | 耗时 |
|---|---|---|---|
| **行为仿真** | 用"假主机"给设计喂激励，看逻辑对不对 | 控制台输出 + 波形 | 秒级 |
| 综合 | Verilog → 查找表/触发器 | `.dcp` | 分钟级 |
| 实现 | 布局布线、算时序 | `.bit` / `.bin` | 分钟级 |
| 上板 | 烧进 Basys 3，插线真机跑 | — | — |

仿真的时间是"假"的：538 ms 的真实过程，仿真器 45 秒跑完；真实板子上只能用 LED 和示波器猜，仿真里想看哪个信号就看哪个。

### 1.2 testbench 是什么

一个**没有端口**的 module（它自己就是最外层）。里面做三件事：例化被测设计、产生激励、检查结果并 `$finish`。

本项目所有 tb 都是**自检型**：每步打印 PASS/FAIL，最后打印 `SIM PASS` / `PASS`。判断标准是看这个，而不是"波形像不像"。

### 1.3 时间尺度（最容易搞错）

```verilog
`timescale 1ns / 1ps
```

| 量 | 数值 |
|---|---|
| 主时钟 100 MHz | 周期 10 ns → `always #5 clk = ~clk;` |
| 1 game tick | 100 μs = 100 000 ns（10 000 个时钟） |
| 消抖阈值 N=50 | 50 × 100 μs = **5 ms** |
| SPI 激励（测试台） | 半周期 1 μs，一字节 24 μs |

> 写 `#150000` 你以为 150 ms，其实是 **150 μs**。旧版 `tb_demo_top` 就栽在这里。

---

## 2. 文件地图

### 2.1 设计源（`fpga/src/`，20 个 .v，全部加入 Vivado 设计源）

```
top.v                      clock/clock_gen.v
time/system_timer.v        time/game_timer.v
input/input_sync.v         input/debounce.v
input/edge_detector.v      input/input_event_fifo.v
protocol/packet_parser.v   protocol/packet_builder.v
protocol/crc16.v
spi/spi_slave.v            spi/rx_fifo.v            spi/tx_fifo.v
audio/audio_event_fifo.v   audio/audio_scheduler.v
audio/voice_bank.v         audio/voice.v
audio/nco.v                audio/note_frequency_rom.v
```

> `fpga/src/` 里不能再放 tb。历史调试脚本已移到 `fpga/tests/legacy/`（不参与一键仿真，也不要加进工程）。

### 2.2 仿真源（`fpga/tests/`，9 个 tb，实测时长）

| 测试台 | 覆盖内容 | 仿真时长 | 跑完耗时 |
|---|---|---|---|
| `tb_crc16` | CRC-16/CCITT-FALSE 标准向量 | 220 ns | 3.1 s |
| `tb_nco` | 发声单元：方波 / 占空比 / 相位连续 | 9.1 ms | 3.3 s |
| `tb_game_timer` | 计时器 START/PAUSE/RESUME/STOP | 4.7 ms | 3.3 s |
| `tb_audio_scheduler` | 调度器：到期启动 / 先停后启 / 暂停停声 | 6.3 ms | 3.4 s |
| `tb_input` | 消抖：短脉冲抑制 + 5 ms 稳定计数 | 21.2 ms | 3.6 s |
| `tb_top_audio` | 顶层：START + NOTE → 蜂鸣器起振 | 111 ms | 8.9 s |
| `tb_top_input` | 顶层：K1~K5 → 10 条 INPUT_EVENT | 92.9 ms | 7.4 s |
| `tb_top_pause` | 顶层：暂停停声 / 恢复复声 / 重玩不卡死 | 362 ms | 24.4 s |
| **`tb_demo_top`** | **端到端 10 步（对应论文 5.2.2）** | **538 ms** | **44.8 s** |

---

## 3. 方式 A：命令行一键跑

```powershell
.\fpga\scripts\run_sim.ps1                      # 全部
.\fpga\scripts\run_sim.ps1 tb_demo_top          # 只跑一个
.\fpga\scripts\run_sim.ps1 tb_demo_top -KeepWork # 保留日志到 %TEMP%\raspbeat_sim
```

双击 `fpga\scripts\run_sim.bat` 同样可以。

脚本按顺序找 `xvlog`：`-VivadoBin` 参数 → `VIVADO_BIN` 环境变量 → `PATH` → 自动扫 `D:\Xilinx\*\Vivado\bin`。
找不到就设一次：

```powershell
$env:VIVADO_BIN = "D:\Xilinx\2026.1\Vivado\bin"
```

---

## 4. 方式 B：Vivado GUI（截图用）

### 4.1 工程准备

1. Create Project，器件 `xc7a35tcpg236-1`（Basys 3）。
2. **设计源**：`fpga/src` 下**全部 20 个 .v**。
3. **仿真源**：`fpga/tests/` 下的 `tb_*.v`（**不要**加 `legacy/`）。
4. `basys3.xdc` 可选（仿真用不到）。

### 4.2 指定仿真顶层（**最容易出错的一步**）

- Sources → Simulation Sources → 右键目标 tb → **Set as Top**
- 或 Flow Navigator → SIMULATION → **Simulation Settings** → `Simulation top module name`

不指定的话 Vivado 可能跑 `tb_crc16`（220 ns 就结束），你会以为"仿真没反应"。

### 4.3 跑

Flow Navigator → SIMULATION → **Run Simulation → Run Behavioral Simulation**

第一次要编译 + elaborate（1~2 分钟），之后改动再跑只需几秒。
每个 tb 都有 `$finish` 会自动停；`tb_demo_top` 还有 800 ms 看门狗。

重新跑：工具栏 **Restart** → **Run All**。

### 4.4 看结论：Tcl Console

`tb_demo_top` 跑完输出（实测）：

```
==============================================================
  RaspBeat FPGA 全链路仿真  (tb_demo_top)
  对应论文 5.2.2 的十个步骤
==============================================================
[STEP  1] PING -> PONG ............ PASS
          CRC 正确 (7cf7)
[STEP  2] PREPARE_GAME ........... PASS  (清队列 / 停声)
[STEP  3] START_GAME ............. PASS  (game_tick 从 0 起走)
[STEP  4] AUDIO_NOTE x3 .......... PASS  (target 0/2000/4000 tick 依次起振)
          voice0 翻转=370   voice1 翻转=232   voice2 翻转=28
[STEP  5] TIME_REQ ............... PASS  (game_tick=4221 ≈ 422 ms)
          CRC 正确 (8171)
[STEP  6] K1 按下 -> INPUT_EVENT .. PASS  (key=K1 DOWN, game_tick=4284)
          CRC 正确 (b2ac)
[STEP  7] K1 抬起 -> INPUT_EVENT .. PASS  (UP, 时间戳 4284 -> 4797 单调递增)
[STEP  8] PAUSE ................... PASS  (停声 + game_tick 冻结于 4913)
[STEP  9] RESUME .................. PASS  (从 4913 继续到 5113)
[STEP 10] STOP_GAME ............... PASS  (计时器停止)
==============================================================
  SIM PASS   (errors=0)
==============================================================
```

> **中文乱码？** Vivado Tcl Console 对 UTF-8 支持不完美。用 `run_sim.ps1` 看（编码正常），或打开 `%TEMP%\raspbeat_sim\xsim_tb_demo_top.log` 并把 VS Code 编码设为 UTF-8。结论只看 `PASS` / `SIM PASS` 这些英文单词即可。

---

## 5. 论文图表逐图操作卡 ★

### 5.0 通用四步

1. **Set as Top**：Sources → Simulation Sources → 右键表格里指定的 tb → Set as Top
2. **加波形**：把卡片里那一段 Tcl 命令整段粘到 **Tcl Console** 回车（会自动加到 Wave 窗口）
3. **Run All**：等它自己 `$finish` 停下
4. **截图**：`F6`（Zoom Fit）看全貌 → `Shift+滚轮` 放大到卡片指定的区间 → 工具栏黄色 marker 定位

小技巧：

- 改显示进制：选中信号按 `Ctrl+E`，或加波形时带 `-radix unsigned`
- 信号太多：Scope 面板搜索框过滤
- 量时间：拖 marker，波形下方显示 `Δ`
- 想改信号名让截图更清楚：双击 Name 列

---

### 5.1 图 3.8 计时器暂停与恢复时序

- **Set as Top**：`tb_game_timer`
- **加波形**（Tcl Console 整段粘贴）：

```tcl
add_wave /tb_game_timer/clk
add_wave /tb_game_timer/rst
add_wave /tb_game_timer/tick_pulse
add_wave /tb_game_timer/start
add_wave /tb_game_timer/pause
add_wave /tb_game_timer/resume
add_wave /tb_game_timer/stop
add_wave /tb_game_timer/game_tick -radix unsigned
add_wave /tb_game_timer/running
```

- **仿真多久**：4.7 ms（点 Run All 几秒就停）
- **截哪一段**：全段（Zoom Fit 即可，无需裁）
- **图上必须能看出的五件事**（这就是"截对了"的判据）：

| 时刻 | 现象 |
|---|---|
| ≈0.3 ms | `start` 一个脉冲 → `game_tick = 0`，`running` 拉高 |
| ≈1.3 ms | `game_tick = 10`（10 个 tick = 1 ms） |
| ≈1.3 ms | `pause` 脉冲 → `running` 拉低，`game_tick` **停在 10** |
| 1.3~3.3 ms | 20 个 `tick_pulse` 过去，`game_tick` 一点没动 |
| ≈3.3 ms | `resume` 脉冲 → `running` 拉高，`game_tick` 从 10 继续，≈4.3 ms 时到 20 |
| ≈4.3 ms | `stop` 脉冲 → `game_tick` 归 0、`running` 拉低，之后不再变化 |

- **对照论文 3.3.4**："暂停时它停止递增……恢复后时间从冻结点继续" —— 波形上"冻结的平台 + 从同一值续走"就是这句话的证据。
- **截图要点**：`game_tick` 一定要显示成**十进制**（默认可能是十六进制 `0A`），否则读者看不出 10 → 20。

> 如果你之前是用 `tb_demo_top` 截的图 3.8：那张图也能用（`u_game/game_tick` 在 4913 处冻结），但信号多、时间跨度 500 ms，不如 `tb_game_timer` 干净。**建议改用 `tb_game_timer` 重截**，一张图就能说清四件事。

---

### 5.2 图 3.9 按键消抖仿真 ★（你问的这个）

- **Set as Top**：`tb_input`
- **加波形**：

```tcl
add_wave /tb_input/clk
add_wave /tb_input/tick_pulse
add_wave /tb_input/key
add_wave /tb_input/key_sync
add_wave /tb_input/u_deb/cnt -radix unsigned
add_wave /tb_input/stable
add_wave /tb_input/down
add_wave /tb_input/up
```

- **仿真多久**：约 22 ms
- **截哪一段**：**全段**（Zoom Fit），图上会自然分成五段

**预期波形（这张图就是"标准答案"，照着比）：**

![tb_input 预期波形](doc/tb_input_expected.png)

- **精确时间点**（xsim 实测；如果你的图跟这张表对不上，说明工程里跑的不是仓库里的这个文件）：

| 时刻 | 事件 |
|---|---|
| 0.2 ms | 用例 1：`key` 拉高（2 ms 短脉冲） |
| 2.2 ms | 用例 1：`key` 回落 → `cnt` 停在 **19**，立刻被打回 0；`stable` 不变、无 `down` |
| 3.2 ~ 4.4 ms | 用例 2：4 段 0.3 ms 抖动（高/低交替） |
| 4.4 ms | 用例 2：`key` 稳定为高，`cnt` 开始从 0 计数 |
| **9.4 ms** | `cnt` 数满 **49** → `stable` 拉高，同时 `down` 出一个窄脉冲（消抖延迟 **4.999 ms**） |
| 14.4 ~ 15.6 ms | 用例 3：释放抖动 |
| **20.6 ms** | `cnt` 再次数满 49 → `stable` 拉低，同时 `up` 出脉冲（延迟 **4.999 ms**） |

- **对照论文 3.3.5**：正文说"每当输入电平与当前输出不一致时，计数器在 tick_pulse 有效时加一，连续累计到阈值（50 个刻度即 5 ms）才更新输出。一旦电平恢复一致，计数器立即清零。"
  → 波形上 `cnt` 的"爬楼梯 + 短脉冲时中途被清零 + 数满 49 才翻转"**就是这句话本身**，这是最容易得分的一张图。
- **截图要点**：
  - `cnt` 必须改成 **Unsigned Decimal**（否则显示 `0x13`，读者看不出 19/49）
  - 画一条 marker 在 `key` 最后上升沿（4.4 ms）、另一条在 `stable` 上升沿（9.4 ms），差值显示 **≈5 000 000 ns**，图上标注"5 ms"最有力
  - 如果整张图太宽，可以只截 **0 ~ 12 ms**（前两个用例），足够说明问题

> **波形对不上怎么办？** 依次检查：
> 1. 打开 `fpga/tests/tb_input.v`，搜索 `[用例 1] 2ms 短脉冲` —— 搜不到说明文件是旧版
> 2. Vivado：Sources → Simulation Sources → 右键 `tb_input` → **Remove File**，再 Add Sources 重新指向 `fpga/tests/tb_input.v`
> 3. Flow Navigator → **Run Behavioral Simulation**（重新 launch 一次，不能只点 Restart）

---

### 5.3 图 3.10 音频调度仿真

- **Set as Top**：`tb_audio_scheduler`
- **加波形**：

```tcl
add_wave /tb_audio_scheduler/game_tick -radix unsigned
add_wave /tb_audio_scheduler/ev_target -radix unsigned
add_wave /tb_audio_scheduler/fifo_empty
add_wave /tb_audio_scheduler/fifo_pop
add_wave /tb_audio_scheduler/start_pulse
add_wave /tb_audio_scheduler/start_id -radix unsigned
add_wave /tb_audio_scheduler/stop_pulse
add_wave /tb_audio_scheduler/stop_id -radix unsigned
add_wave /tb_audio_scheduler/stop_all
add_wave /tb_audio_scheduler/ctrl_pause
add_wave /tb_audio_scheduler/ctrl_resume
```

- **仿真多久**：6.3 ms
- **截哪一段**：0 ~ 6.5 ms（全段）
- **图上必须能看出的四件事**：

| 时刻 | 现象 |
|---|---|
| 0 ~ 1.0 ms | `fifo_empty=0`（有事件）但 `start_pulse=0` —— **未到 target 不启动** |
| ≈1.0 ms | `game_tick` 到 `ev_target=10` → `fifo_pop` + `start_pulse`（voice 3） |
| ≈2.0 ms | **同一时刻** `stop_pulse`(id=3) 与 `start_pulse`(id=3)：前一个音符结束、后一个同 voice 开始 —— **先停后启** |
| ≈4.0 ms | `ctrl_pause` → `stop_all` 脉冲；之后 0.5 ms 无任何 `start_pulse`（暂停期间不启动） |
| ≈5.0 ms | `ctrl_resume` → 6.0 ms 时新事件正常 `start_pulse` |

- **对照论文 3.3.6**："先处理所有到期的停止请求，再处理队首的启动请求" —— 2.0 ms 处两个脉冲同刻出现、`stop_id == start_id`，就是证据。
- **截图要点**：`stop_all` 是"暂停时全部静音"的关键信号，别漏。

---

### 5.4 图 3.11 发声单元输出波形

- **Set as Top**：`tb_nco`
- **加波形**：

```tcl
add_wave /tb_nco/clk
add_wave /tb_nco/enable
add_wave /tb_nco/phase_inc -radix unsigned
add_wave /tb_nco/u/phase -radix hex
add_wave /tb_nco/square
```

- **仿真多久**：9.1 ms
- **截哪一段**：
  - **方案 A（推荐）**：1 ~ 7 ms —— 能看到 2~3 个完整方波周期
  - **方案 B**：7 ~ 9.1 ms —— 专门展示"enable 拉低 → square 变 0、phase 平台保持 → enable 恢复后从同一相位继续"
- **图上必须能看出的三件事**：

| 现象 | 数据（实测） |
|---|---|
| 方波周期 | **2.272 ms**（= 1/440 s，A4） |
| 占空比 | 49.9%（半个周期 113 635 个时钟） |
| `enable=0` 期间 | `square` 立即为 0，`u/phase` **水平不动**（不清零）；恢复后从同一值继续 → **相位连续** |

- **对照论文 3.3.7**："取累加器的最高位作为方波输出""不是把累加器清零，而是直接把输出拉低……恢复使能后相位从当前值继续" —— 方案 B 的波形正是这段话。
- **截图要点**：`u/phase` 用 **Hex** 显示（相位值很大，十进制看不出"平台"），`square` 用二进制。

---

### 5.5 图 3.12 / 图 5.12 FPGA 资源利用率

**不是仿真**，是综合/实现后的报告：

1. Flow Navigator → SYNTHESIS → **Run Synthesis**（或直接用现成的 `fpga/vivado/` 工程）
2. 打开 **Report Utilization**
3. 截图 LUT / FF / BRAM / IO 那张表

命令行：

```powershell
vivado -mode batch -source fpga/scripts/build.tcl
```

---

### 5.6 图 3.13 位流下载与脱机运行

真机照片/截图，与仿真无关：Hardware Manager 下载 `.bit`、或烧写 Flash 后的板子照片。

---

### 5.7 图 5.2 SPI 从机事务波形

- **Set as Top**：`tb_demo_top`
- **加波形**：

```tcl
add_wave /tb_demo_top/spi_cs
add_wave /tb_demo_top/spi_sclk
add_wave /tb_demo_top/spi_mosi
add_wave /tb_demo_top/spi_miso
add_wave /tb_demo_top/u_top/parser_diag -radix hex
```

- **截哪一段**：**0 ~ 400 μs**（STEP 1 的 PING/PONG 事务）
- **图上应该看到**：
  - `spi_cs` 两次低电平：第一次发 13 字节 PING（MOSI），第二次读回 14 字节 PONG（MISO）
  - MISO 上出现的字节序列是 `00 52 50 01 02 00 00 00 00 00 00 00 F7 7C`
    （第 1 个 `00` 是前置填充字节，`52 50` 是魔数，`02` 是 PONG）
  - `parser_diag` 在收到有效包时从 `AA` 变 `50`
- **放大技巧**：把 marker 放在 `spi_cs` 第一个下降沿，`Shift+滚轮` 放大到能看清每一位；要"一张图看完整事务"就保持 400 μs 不放大。

---

### 5.8 图 5.3 音频调度波形（系统级）

- **Set as Top**：`tb_demo_top`
- **加波形**：

```tcl
add_wave /tb_demo_top/u_top/u_af/empty
add_wave /tb_demo_top/u_top/u_sched/fifo_pop
add_wave /tb_demo_top/u_top/u_sched/start_pulse
add_wave /tb_demo_top/u_top/u_sched/start_id -radix unsigned
add_wave /tb_demo_top/u_top/u_sched/stop_pulse
add_wave /tb_demo_top/u_top/u_sched/stop_id -radix unsigned
add_wave /tb_demo_top/buzzers -radix binary
add_wave /tb_demo_top/u_top/u_game/game_tick -radix unsigned
```

- **截哪一段**：**0 ~ 430 ms**（STEP 4 的三个 NOTE 依次起振）
- **图上应该看到**：
  - `u_af/empty` 变 0（收到 3 个 NOTE）→ 每被取走一次出现一个 `fifo_pop`
  - `buzzers[0]` 在 START 后立刻出现方波（target=0）
  - `buzzers[1]` 在 **200 ms** 处起振（target=2000 tick）
  - `buzzers[2]` 在 **400 ms** 处起振（target=4000 tick）
  - 起振时刻与 `start_pulse` 严格对齐

> 模块级（更干净）也可以用 `tb_audio_scheduler`，见 5.3。

---

### 5.9 图 5.4 计时器暂停与恢复波形（系统级）

与 **图 3.8 同样的内容**，只是用系统级 `tb_demo_top`：

- **Set as Top**：`tb_demo_top`
- **加波形**：

```tcl
add_wave /tb_demo_top/u_top/u_game/game_tick -radix unsigned
add_wave /tb_demo_top/u_top/u_game/running
add_wave /tb_demo_top/u_top/game_pause
add_wave /tb_demo_top/u_top/game_resume
add_wave /tb_demo_top/buzzers -radix binary
```

- **截哪一段**：**485 ~ 520 ms**
- **图上应该看到**：`game_tick` 在 4913 处形成平台（≈20 ms 不动）、`buzzers` 全 0；RESUME 后从 4913 继续到 5113。
- **建议**：图 3.8 用 `tb_game_timer`（干净），图 5.4 用 `tb_demo_top`（系统级），两张互补。

---

### 5.10 图 5.5 按键消抖波形（系统级）

- **Set as Top**：`tb_demo_top`
- **加波形**：

```tcl
add_wave /tb_demo_top/keys_in -radix binary
add_wave /tb_demo_top/u_top/key_sync -radix binary
add_wave /tb_demo_top/u_top/key_stable -radix binary
add_wave /tb_demo_top/leds -radix binary
add_wave /tb_demo_top/u_top/u_game/game_tick -radix unsigned
```

- **截哪一段**：**423 ~ 490 ms**（STEP 6/7，K1 按下 50 ms 再抬起）
- **图上应该看到**：`keys_in[0]` 拉高 → **5 ms 后** `key_stable[0]` 拉高（同时 `leds[0]` 点亮）→ 保持 50 ms → 释放，同样 5 ms 后 `key_stable` 回落。

> 模块级细节（计数器爬楼梯、短脉冲被抑制）用 `tb_input`，见 5.2。

---

### 5.11 图 5.6 端到端演示仿真波形

- **Set as Top**：`tb_demo_top`
- **加波形**（这张是"总览"，信号要多）：

```tcl
add_wave /tb_demo_top/spi_cs
add_wave /tb_demo_top/spi_mosi
add_wave /tb_demo_top/spi_miso
add_wave /tb_demo_top/keys_in -radix binary
add_wave /tb_demo_top/leds -radix binary
add_wave /tb_demo_top/u_top/u_game/game_tick -radix unsigned
add_wave /tb_demo_top/u_top/u_game/running
add_wave /tb_demo_top/u_top/u_sched/start_pulse
add_wave /tb_demo_top/u_top/u_sched/stop_pulse
add_wave /tb_demo_top/buzzers -radix binary
add_wave /tb_demo_top/u_top/parser_diag -radix hex
```

- **截哪一段**：**全段 0 ~ 540 ms**，Zoom Fit
- **图上应该看到**（十个步骤从左到右）：
  1. 0.4 ms：SPI 事务（PING/PONG）
  2. 0.7 ms：PREPARE
  3. 1.1 ms：START → `running` 拉高、`game_tick` 开始递增
  4. 2~3 ms：三条 NOTE 入队，`buzzers` 陆续出现方波（200 ms、400 ms 各再起一个）
  5. 422 ms：一次 SPI 事务读时间
  6. 428~479 ms：`keys_in[0]` / `leds[0]` 变化
  7. 同上（事件报文）
  8. 491 ms：PAUSE → `buzzers` 全 0、`game_tick` 平台
  9. 511 ms：RESUME → `game_tick` 继续
  10. 531 ms：STOP → `running` 拉低
- **截图要点**：信息密度高，建议**窗口最大化**、信号名用短别名（`gt`、`buzz`），并用 marker 标出 ①~⑩的位置。

---

### 5.12 图 5.7 仿真结果报告

直接截 **Tcl Console**（或 `run_sim.ps1` 的汇总表）：

- 要求：能看到 `[STEP 1]` ~ `[STEP 10]` 全部 `PASS`，最后 `SIM PASS (errors=0)`
- 截 Tcl Console 时把窗口拉高，一次截全 10 行
- 如果中文乱码，用 `run_sim.ps1` 的终端截图（编码正常）

---

## 6. 常见报错速查

| 现象 | 原因 | 解决 |
|---|---|---|
| `port 'pkt' must not be declared to be an array` | `.v` 用了 SV 数组端口 | 已修复（tb 改成纯 Verilog-2001 + 模块级 `rom[]`） |
| `keyword 'sequence' used in incorrect context` | 用 `xvlog -sv` 编设计源（`top.v` 有信号叫 `sequence`） | **不要加 `-sv`** |
| `module xxx not found` | 设计源没加全 | `fpga/src` 递归全加（20 个 .v） |
| 仿真瞬间结束、没有输出 | 顶层选错了（跑到 `tb_crc16`） | 设 `Simulation top module name` |
| 仿真一直不停 | tb 没有 `$finish` / 流程卡住 | 本项目 tb 都有 `$finish` + 看门狗 |
| 波形全是 X | 复位没释放 / 时钟没接 | 检查 `clk` 有跳变、`rst` 已变 0 |
| MISO 全是 `AA` | tx_fifo 已空（`0xAA` 是诊断字节） | 正常，说明没有待读响应 |
| Tcl Console 中文乱码 | 控制台编码 | 用 `run_sim.ps1`，或看 `%TEMP%\raspbeat_sim\xsim_*.log` |
| `Failed to open handle xvlog.log` | 工作目录不可写 | 用 `%TEMP%`（脚本已处理） |
| `game_tick` 显示 `0A` 看不懂 | 十六进制显示 | 选中 → `Ctrl+E` → Unsigned Decimal |

---

## 7. 自己改 tb 的规则

1. **只写 Verilog-2001**：不要数组端口、不要 `task` 的数组参数、不要 `logic/always_ff/$sformatf`、变量名避开 SV 关键字（`sequence`/`property`/`buf`/`checker`）。
   需要传数组 → **模块级数组 + 偏移**（见 `tb_demo_top` 的 `rom[]` + `send_rom(base, nbytes)`）。
2. **必须自检 + `$finish`**：打印 `PASS` / `FAILED: n error(s)`，否则一键脚本无法判定。
3. **长流程加看门狗**：
   ```verilog
   initial begin
       #800000000;                 // 800 ms 上限
       $display("SIM TIMEOUT");
       $finish;
   end
   ```
4. **控制脉冲要与时钟对齐**（否则可能整个落在两个上升沿之间被漏采）：
   ```verilog
   @(negedge clk); ctrl = 1'b1;
   @(negedge clk); ctrl = 1'b0;
   ```
5. **tick_pulse 必须"1 个时钟周期宽 + 与 clk 同步"**：手动 `#10 tick_pulse=1; #10 tick_pulse=0;` 会因为与 10 ns 时钟同宽而采不到；加宽到 100 ns 又会让计数器一次加 10 倍。正确做法照 `tb_input` / `tb_game_timer` 里的分频器写。
6. **SPI 主机时序（Mode 0）**：MOSI 先变 → `#1000` → `sclk=1` → 等 200 ns 采样 MISO → `sclk=0`。
7. **读响应要扫描 `52 50`**，不要猜固定偏移：`spi_slave` 每个 CS 事务会多 pop 1 个 tx 字节。
8. **一个事件一次事务**：产生事件后立刻读走，别攒着。
9. **CRC 不要手算**：

   ```bash
   python -c "import sys,struct; sys.path.insert(0,'src'); import hardware.fpga_protocol as P; print(P.encode_packet(P.AUDIO_NOTE,0,8,struct.pack('<IBBI',0,0,69,5000)).hex(' '))"
   ```

---

## 附录 A 协议报文

```
MAGIC(2) VERSION(1) TYPE(1) FLAGS(1) LENGTH(2 LE) SEQUENCE(4 LE) PAYLOAD CRC16(2 LE)
CRC 覆盖 VERSION..PAYLOAD，不含 MAGIC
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

`AUDIO_NOTE` payload = `target(4 LE) voice(1) note(1) duration(4 LE)`，单位 tick（100 μs）。
`INPUT_EVENT` payload = `key(1) type(1) game_tick(4 LE) system_tick(4 LE) event_seq(4 LE)`，key 1~5，type 1=DOWN / 2=UP。

## 附录 B 命令速查

```powershell
.\fpga\scripts\run_sim.ps1                       # 全部
.\fpga\scripts\run_sim.ps1 tb_input              # 只跑一个
.\fpga\scripts\run_sim.ps1 tb_demo_top -KeepWork # 保留日志

# 手工三步
xvlog  <20 个设计源> <tb 文件>
xelab  tb_demo_top -s demo --debug typical
xsim   demo -R
```
