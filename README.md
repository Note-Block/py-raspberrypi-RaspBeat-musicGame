# RaspBeat — 4K 下落式音乐游戏（Raspberry Pi 4B + Basys 3 FPGA）

本项目使用 Raspberry Pi 4B-2G + Digilent Basys 3（Artix-7 XC7A35T）+ 128×64 I2C
单色屏幕 + 自制 5 键小键盘（5 个鼠标微动）+ 8 个三线无源蜂鸣器，实现一个传统 4K
下落式音乐游戏。

- Raspberry Pi：高层游戏逻辑（状态机、MIDI/JSON/PNG 加载验证、谱面解析、Voice 分配、
  判定、血量/得分/连击/评分、UI/framebuffer 绘制、I2C 屏幕、成绩、截图）。
- Basys 3 FPGA：确定性硬件时序（100 MHz 时钟、Game/System Time、K1~K5 采集与消抖、
  输入事件时间戳、SPI 从机、音乐事件队列、8 声部 NCO 方波、暂停/继续/停止）。

## 硬件列表

- Raspberry Pi 4B-2G
- Digilent Basys 3 FPGA（XC7A35T）
- 128×64 I2C 单色屏幕
- 自制 5 键小键盘（双面洞洞板 + 5 个鼠标微动，共阳接法）
- 8 个三线无源蜂鸣器（VCC / I/O / GND）

## 接线表

Pmod 分配（引脚定义见 `fpga/constraints/basys3.xdc`）：

| Pmod | 用途 |
|------|------|
| JA | 8 个蜂鸣器 Voice1~8（JA1/2/3/4/7/8/9/10） |
| JB | K1~K5 输入（JB1/2/3/4/7） |
| JC | Pi ↔ FPGA SPI（JC1 SCLK / JC2 MOSI / JC3 MISO / JC4 CS） |

Raspberry Pi 侧：SPI0（GPIO8/9/10/11）、I2C1（GPIO2/3）。

> 实际 FPGA 管脚号以 `fpga/constraints/basys3.xdc` 为准，不允许在 Python 中硬编码。

## 参数说明

```
python main.py [-play A|B|C|NONE [延迟ms]] [-S] [-SS] [-MS]
```

| 参数 | 取值 | 含义 |
|------|------|------|
| `-play` | `NONE`（默认） | 真实按键，血量归零即失败 |
| `-play` | `A` | 全 PURE 自动演奏（用于验证谱面与音频链路，不会死） |
| `-play` | `B` | 模拟人手，默认 ±120 ms 随机偏移；不会死 |
| `-play B 80` | 数字 | 指定 `B` 模式的随机偏移为 ±80 ms（省略则为 120） |
| `-play` | `C` | 真实按键但不死（调试判定用） |
| `-S` | — | 关卡内静音（标题/菜单/结算音乐不受影响） |
| `-SS` | — | 仅结算界面静音 |
| `-MS` | — | 标题音乐 + 菜单预览音乐静音 |

示例：

```bash
python main.py                      # 真机：真实按键
python main.py -play A              # 真机：自动演奏验证
python main.py -play B 80 -S        # 真机：模拟人手 ±80ms，关卡内静音
python main.py -play C              # 真机：调试判定
```

> 无需树莓派与 FPGA 的桌面模拟运行（`python main.py -simulate`，pygame 窗口 +
> 方波合成 + 键盘）在 `main` 分支提供；本分支（`old`）对应论文所描述的实现版本，
> 代码与论文保持一致，不包含该功能。

## 安装 Python 依赖

**Windows 开发机**（纯逻辑/渲染，无需硬件）：

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .[dev]
```

**Raspberry Pi**（完整硬件）：

```bash
# 1. 启用 SPI 与 I2C 接口
sudo raspi-config    # Interface Options -> SPI -> Yes；I2C -> Yes
# 或直接改 /boot/firmware/config.txt 加：dtparam=spi=on dtparam=i2c_arm=on，然后重启

# 2. 装依赖
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
pip install -e .[dev]
```

## 运行纯 Python 测试

```bash
pytest
```

纯 Python 核心逻辑（判定、得分、Voice 分配、渲染）无需真实硬件即可测试，使用
`FakeFpgaLink` / `FakeDisplay` 替代硬件。

## 运行 FPGA 仿真

**一键跑全部 9 个测试台（需要已安装 Vivado）：**

```powershell
.\fpga\scripts\run_sim.ps1              # 全部，约 1 分钟，最后打印汇总
.\fpga\scripts\run_sim.ps1 tb_demo_top  # 只跑全链路演示
```

**在 Vivado GUI 里跑（看波形）+ 仿真入门、波形读法、常见报错，
以及【论文每一张仿真图该 Set as Top 哪个 tb、加哪些波形、截哪一段】，
见 [fpga/SIMULATION.md](fpga/SIMULATION.md) 第 5 节「论文图表逐图操作卡」。**

| 测试台 | 覆盖内容 |
|---|---|
| `tb_demo_top` | 全链路 10 步：PING→PREPARE→START→3×AUDIO_NOTE→按键→PAUSE→RESUME→STOP（自检，`SIM PASS`） |
| `tb_top_pause` | 暂停停声 / 计时冻结 / 恢复复声 / 重玩不卡死 |
| `tb_top_input` | K1~K5 按下松开 → 10 条 INPUT_EVENT（含 CRC 校验） |
| `tb_top_audio` | START + AUDIO_NOTE → 蜂鸣器起振 |
| `tb_input` | 消抖 5 ms + 边沿检测 |
| `tb_game_timer` / `tb_audio_scheduler` / `tb_nco` / `tb_crc16` | 模块级单元测试 |

> `fpga/src/` 只放设计源；`fpga/tests/legacy/` 是历史调试脚本，不参与一键仿真。

## 使用 Vivado 生成 bitstream

```bash
vivado -mode batch -source fpga/scripts/build.tcl
```

## 下载 bitstream 到 Basys 3

开发期优先 JTAG：Vivado Hardware Manager 直接下载 `.bit`（掉电不保留）。
详见仓库中的 `build_fpga.bat` 与 `program_fpga.bat`。

## 默认 SPI / I2C 参数

- SPI：Mode 0，bring-up 速率 2 MHz（可调至 4 MHz+）。
- I2C：地址/时钟在 `src/config.py` 中配置，启动自检时探测。

## 故障排查

问题定位主要依靠终端日志输出（日志级别可在 `src/game_log.py` 中调整）与 `tests/` 下的用例。

