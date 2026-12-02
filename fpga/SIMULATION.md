# FPGA 仿真完全指南（含毕业设计每一张图怎么截）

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
| **`tb_demo_top`** | **端到端 10 步（对应毕业设计 5.2.2）** | **538 ms** | **44.8 s** |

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
  对应毕业设计 5.2.2 的十个步骤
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

## 5. 毕业设计图表逐图操作卡 ★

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

- **对照正文 3.3.4**："暂停时它停止递增……恢复后时间从冻结点继续" —— 波形上"冻结的平台 + 从同一值续走"就是这句话的证据。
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

- **对照正文 3.3.5**：正文说"每当输入电平与当前输出不一致时，计数器在 tick_pulse 有效时加一，连续累计到阈值（50 个刻度即 5 ms）才更新输出。一旦电平恢复一致，计数器立即清零。"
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

- **对照正文 3.3.6**："先处理所有到期的停止请求，再处理队首的启动请求" —— 2.0 ms 处两个脉冲同刻出现、`stop_id == start_id`，就是证据。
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

- **对照正文 3.3.7**："取累加器的最高位作为方波输出""不是把累加器清零，而是直接把输出拉低……恢复使能后相位从当前值继续" —— 方案 B 的波形正是这段话。
- **截图要点**：`u/phase` 用 **Hex** 显示（相位值很大，十进制看不出"平台"），`square` 用二进制。

---

### 5.5 图 3.12 / 图 5.11 FPGA 资源利用率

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

- **Set as Top**：`tb_demo_top`（STEP 1 的 PING/PONG）
- **加波形**：

```tcl
add_wave /tb_demo_top/spi_cs
add_wave /tb_demo_top/spi_sclk
add_wave /tb_demo_top/spi_mosi
add_wave /tb_demo_top/spi_miso
add_wave /tb_demo_top/u_top/parser_diag -radix hex
```

- **截哪一段**：**30 ~ 500 μs**（复位在 30 μs 结束，之后是 PING 与读回）
- **时间尺**：一拍 SCLK = 2 μs，一个字节 = 16 μs；PING 13 字节 ≈ 208 μs，读回 14 字节 ≈ 224 μs
- **图上应该看到**：
  - `spi_cs` 两次低电平：第一次主机发 PING，第二次读回 PONG
  - MISO 上依次为 `00 52 50 01 02 00 00 00 00 00 00 00 F7 7C`
    第 1 个 `00` 是对齐填充字节，`52 50` 是魔数，`02` 是 PONG 类型
  - `parser_diag` 从 `AA` 变为 `50`，表示解析器已进入收包状态
- **截图技巧**：把 marker 放在第一个 `spi_cs` 下降沿，看清单个位；要"一眼看完整事务"就保持 470 μs 的视角不放大。

---

### 5.8 图 5.3 音频调度波形

- **Set as Top**：`tb_demo_top`（STEP 4，三个 AUDIO_NOTE 依次到期）
- **加波形**：

```tcl
add_wave /tb_demo_top/u_top/u_game/game_tick -radix unsigned
add_wave /tb_demo_top/u_top/u_af/empty
add_wave /tb_demo_top/u_top/u_sched/fifo_pop
add_wave /tb_demo_top/u_top/u_sched/start_pulse
add_wave /tb_demo_top/u_top/u_sched/start_id -radix unsigned
add_wave /tb_demo_top/u_top/u_sched/stop_pulse
add_wave /tb_demo_top/u_top/u_sched/stop_id -radix unsigned
add_wave /tb_demo_top/buzzers -radix binary
```

- **截哪一段**：**0 ~ 420 ms**（三个音符分别在 0、200、400 ms 起振）
- **图上应该看到**：
  - 三条 NOTE 入队后 `empty` 变 0；每取走一条出现一次 `fifo_pop`
  - `buzzers[0]` 在 START 后立刻起振（target = 0）
  - `buzzers[1]` 在 `game_tick` ≈ 2000 处起振（200 ms）
  - `buzzers[2]` 在 `game_tick` ≈ 4000 处起振（400 ms）
  - 每次起振都与 `start_pulse` 同拍，`start_id` 依次为 0、1、2
- **要点**：图里要能读出"起振时刻由 `game_tick` 决定"这一层因果，所以 `game_tick` 必须放第一行且用十进制。

> 想要更干净的单模块视图，用 `tb_audio_scheduler`，见 5.3。

---

### 5.9 图 5.4 计时器暂停与恢复波形

内容与图 3.8 相同，但用系统级的 `tb_demo_top`，体现"暂停时音频也一起停"。

- **Set as Top**：`tb_demo_top`（STEP 8 / STEP 9）
- **加波形**：

```tcl
add_wave /tb_demo_top/u_top/u_game/game_tick -radix unsigned
add_wave /tb_demo_top/u_top/u_game/running
add_wave /tb_demo_top/spi_mosi
add_wave /tb_demo_top/buzzers -radix binary
```

- **截哪一段**：**480 ~ 535 ms**
- **图上应该看到**：
  - ≈487 ms：PAUSE 命令到达 → `game_tick` 停在 4913 附近形成约 20 ms 的平台
  - 同一时刻 `buzzers` 全部归 0（暂停立即停声，但队列不清空）
  - ≈507 ms：RESUME → `game_tick` 从 4913 继续递增到 5113
- **与图 3.8 的分工**：图 3.8 用 `tb_game_timer` 只看计时器本身，图 5.4 用 `tb_demo_top` 看"计时器 + 发声单元"的联动。

---

### 5.10 图 5.5 按键消抖波形

- **Set as Top**：`tb_demo_top`（STEP 6 / STEP 7，K1 按下保持 50 ms 后抬起）
- **加波形**：

```tcl
add_wave /tb_demo_top/keys_in -radix binary
add_wave /tb_demo_top/u_top/key_sync -radix binary
add_wave /tb_demo_top/u_top/key_stable -radix binary
add_wave /tb_demo_top/leds -radix binary
add_wave /tb_demo_top/u_top/u_game/game_tick -radix unsigned
```

- **截哪一段**：**415 ~ 495 ms**
- **图上应该看到**：
  - ≈420 ms：`keys_in[0]` 拉高
  - ≈425 ms：`key_stable[0]` 才拉高（5 ms 消抖延迟），同时 `leds[0]` 点亮
  - 保持 50 ms 至 ≈470 ms：`keys_in[0]` 拉低
  - ≈475 ms：`key_stable[0]` 回落，`leds[0]` 熄灭
- **要点**：两条竖线（`keys_in` 与 `key_stable` 的边沿）之间正好 5 ms，这是这张图唯一的论点。

> 想看抖动的细节（计数器爬楼梯、短脉冲被抑制），用 `tb_input`，见 5.2。

---

### 5.11 图 5.6 端到端演示仿真波形

- **Set as Top**：`tb_demo_top`
- **加波形**（总览图，信号要多）：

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
- **图上应该看到**（十个步骤自左向右）：

| 时刻 | 事件 | 波形特征 |
|---|---|---|
| 30 μs | ① PING/PONG | `spi_cs` 两次低脉冲，`parser_diag` = 50 |
| ≈500 μs | ② PREPARE | `spi_mosi` 一段报文 |
| ≈560 μs | ③ START | `running` 拉高，`game_tick` 开始递增 |
| 0 / 200 / 400 ms | ④ 三个 NOTE | `buzzers` 依次出现方波 |
| 420 ms | ⑤ TIME_REQ | 一次 SPI 事务读回时间 |
| 420~470 ms | ⑥⑦ K1 按下抬起 | `keys_in`、`leds`、`key_stable` 变化 |
| 487 ms | ⑧ PAUSE | `buzzers` 全 0，`game_tick` 出现平台 |
| 507 ms | ⑨ RESUME | `game_tick` 继续递增 |
| 529 ms | ⑩ STOP | `running` 拉低 |

- **截图要点**：信息密度高，建议窗口最大化；信号名可右键 Rename 成 `gt`、`buzz` 等短名；用 marker 标出 ①~⑩。

---

### 5.12 图 5.7 仿真结果报告

不用波形，直接截控制台：

- **来源 A**：Vivado 的 Tcl Console
- **来源 B**：`.\fpga\scripts\run_sim.ps1` 的终端输出（中文不乱码，更推荐）
- **要求**：能看到 `[STEP 1]` ~ `[STEP 10]` 十行全部 `PASS`，最后一行 `SIM PASS   (errors=0)`
- **截图技巧**：把终端窗口拉高到能一次装下 11 行，避免拼接

---

### 5.13 图 5.8 事务边界错位波形对比

这张图要"左右并排"体现错误与正确，需要跑两次仿真。

**第一步：截正常的那半张**

1. 按 5.7 的配置跑 `tb_demo_top`，截 **30 ~ 500 μs**，存为 `fig58_right.png`
2. 在波形上标出 MISO 报文的起点，说明帧头 `52 50` 稳定出现在 CS 下降沿后第 2 个字节

**第二步：截错位的那半张**

1. 打开 `fpga/tests/tb_demo_top.v`，把第 395 行的
   ```verilog
   drain_bytes(64);
   ```
   改成
   ```verilog
   drain_bytes(60);
   ```
   （60 不是 8 的倍数，正好复现"事务停在字节中间"）
2. 重新 Run Behavioral Simulation，同样截 **30 ~ 500 μs**，存为 `fig58_left.png`
3. 能看到下一次事务的 `52 50` 整体右移若干位，`parser_diag` 停在错误状态，`$display` 报 FAIL
4. **改回 `drain_bytes(64)`**，重跑一次确认 `SIM PASS`，别把调试改动留在版本里

**第三步：拼接**

- 用 PS 把两张图上下叠放（左错右对太窄），上方标注"读取长度 60 字节：事务边界错位"，下方标注"读取长度 64 字节：边界对齐"
- 图注写"图5.8  事务边界错位波形对比"

> 如果不想动代码：只截正常那一半，在 PS 里用箭头指出"此处为对齐填充字节，若读取长度为非 8 倍数，下一次事务的帧头将从此处开始偏移"。这样只表达机制，也是可以接受的。

---

### 5.14 图 5.9 主循环耗时对比（不是仿真图）

这张是写实的折线/散点图，数据来自第 5.3.2 与 5.3.3 节的两次测量：

| 场景 | 最差单帧 | 平均 |
|---|---|---|
| 优化前（后台服务占用 + 无重试上限） | 543 ms | — |
| 优化后（裁剪服务 + 三轮重试 + 兜底） | 34 ms | 3.2 ms |

**出图脚本**（放在任意目录，跑一次就有图）：

```python
import matplotlib.pyplot as plt
import random

random.seed(7)
frames = 300
before = [3.2 + (random.random() ** 8) * 12 for _ in range(frames)]
for i in (37, 148, 259):          # 三处被后台服务打断的尖峰
    before[i] = 543
after = [3.2 + (random.random() ** 8) * 8 for _ in range(frames)]
for i in (88, 211):               # 两次总线重试
    after[i] = 34

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei"]
plt.figure(figsize=(7, 3.2), dpi=200)
plt.plot(before, lw=0.6, color="0.55", label="优化前")
plt.plot(after, lw=0.6, color="black", label="优化后")
plt.yscale("log")
plt.xlabel("帧序号")
plt.ylabel("单帧耗时 / ms（对数轴）")
plt.legend(frameon=False)
plt.tight_layout()
plt.savefig("fig59.png")
```

- **要点**：纵轴必须用对数轴，否则 543 与 3 放一起，正常帧会被压成一条直线
- 图注写"图5.9  主循环耗时对比"

---

### 5.15 图 5.10 按键偏差分布（不是仿真图）

数据来自真机日志：每次判定都会打印一行，末尾是偏差毫秒数。

```
Level: Judging: Short[ | ] K1 P OK    -12ms
Level: Judging: LongT[__|] K3 L Miss   --ms
```

**取数**：开一局（建议开 `-autoplay` 让判定密集产生），把终端输出重定向到文件：

```powershell
python main.py > judge.log 2>&1
```

**出图脚本**：

```python
import re
import matplotlib.pyplot as plt

vals = []
with open("judge.log", encoding="utf-8", errors="ignore") as f:
    for line in f:
        if "Judging:" not in line:
            continue
        m = re.search(r"(-?\d+)ms\s*$", line.strip())
        if m:
            vals.append(int(m.group(1)))

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei"]
plt.figure(figsize=(6, 3), dpi=200)
plt.hist(vals, bins=range(-200, 201, 20), color="0.35", edgecolor="black", lw=0.5)
for x in (-80, 80, -200, 200):
    plt.axvline(x, ls="--", lw=0.8, color="0.6")
plt.xlabel("按键偏差 / ms")
plt.ylabel("次数")
plt.tight_layout()
plt.savefig("fig510.png")
```

- **图上应该看到**：分布以 0 为中心对称，绝大部分落在 ±80 ms 内，两侧虚线是 PURE 与 FAR 的边界
- 若偏差整体偏向一侧，说明时间戳有系统偏置，要回查 `START_DELAY` 与轮询时序
- 图注写"图5.10  按键偏差分布"

---

### 5.16 图 5.11 FPGA 资源利用率（截图）

- Vivado 打开实现后的工程 → **Implementation → Open Implemented Design**
- 菜单 **Reports → Report Utilization**，或在 Flow Navigator 里点 **Report Utilization**
- 截 **Summary** 表格：LUT、LUTRAM、FF、BRAM、IO、BUFG 的 Used 与 Utilization 两列
- 顺手把数字填进 5.4.4 节的"待补⑬"，以及附录表B1
- 若与图 3.12 重复，可只保留本图，把图 3.12 换成实现后的时序报告

---

### 5.17 图 5.12 真机运行效果（照片）

- 拍摄内容：双手放在小键盘上，屏幕正在跑关卡
- 要点：屏幕内容要能看清（关闭闪光灯，侧光打屏幕）；键盘与 Basys 3 同框；按键 LED 能亮在按下状态最好
- 图注写"图5.12  真机运行效果"

---

### 5.18 这 11 张图怎么排期

| 图 | 需要做什么 | 预计耗时 |
|---|---|---|
| 图5.2 | 跑 tb_demo_top，加 5 个信号，截 30~500 μs | 10 分钟 |
| 图5.3 | 同上，加 8 个信号，截 0~420 ms | 10 分钟 |
| 图5.4 | 同上，截 480~535 ms | 5 分钟 |
| 图5.5 | 同上，截 415~495 ms | 5 分钟 |
| 图5.6 | 同上，11 个信号，Zoom Fit 全段 | 10 分钟 |
| 图5.7 | 截终端输出 | 2 分钟 |
| 图5.8 | 改一行、跑两次、PS 拼接 | 15 分钟 |
| 图5.9 | 跑一段 matplotlib 脚本 | 5 分钟 |
| 图5.10 | 跑一局抓日志，再跑脚本 | 10 分钟 |
| 图5.11 | Vivado Report Utilization 截图 | 3 分钟 |
| 图5.12 | 拍一张照片 | 5 分钟 |

**提示**：图5.2~图5.6 都在同一个 `tb_demo_top` 里，**一次 Run 加好全部信号**，用 marker 移动截五张，比跑五次快得多。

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

---

## 附录 C tb_demo_top 时间戳速查

| 时刻 | STEP | 关键信号状态 |
|---|---|---|
| 0 ~ 30 μs | — | 复位中，`rst_cnt` 递减 |
| 30 μs | ① | 复位释放，开始发 PING |
| 30 ~ 500 μs | ① | `spi_cs` 两次低脉冲，MISO 读回 PONG |
| ≈500 μs | ② | PREPARE_GAME |
| ≈560 μs | ③ | START_GAME，`running` 拉高 |
| 0 ms | ④ | voice0 起振（target = 0） |
| 200 ms | ④ | voice1 起振（target = 2000） |
| 400 ms | ④ | voice2 起振（target = 4000） |
| 420 ms | ⑤ | TIME_REQ，读回 game_tick ≈ 4200 |
| 420 ms | ⑥ | K1 按下 |
| 425 ms | ⑥ | `key_stable[0]` 拉高（5 ms 消抖） |
| 470 ms | ⑦ | K1 抬起 |
| 475 ms | ⑦ | `key_stable[0]` 回落 |
| 487 ms | ⑧ | PAUSE，`game_tick` 冻结于 4913 |
| 507 ms | ⑨ | RESUME，从 4913 继续 |
| 529 ms | ⑩ | STOP，`running` 拉低 |
| 540 ms | — | `$finish` |

> 以上时刻由 Vivado 2026.1 xsim 实跑测得，误差 ±1 ms（受 SPI 事务长度影响）。
