# RaspBeat — 4K下落式音乐游戏

本项目使用 Raspberry Pi 4B、Digilent Basys 3、SSD1306屏幕、自制5键小键盘、8个三线无源蜂鸣器，实现一个传统 4K
下落式音乐游戏。

- Raspberry Pi：高层游戏逻辑：状态机、MIDI JSON PNG加载验证、谱面解析、Voice 分配、
  判定、血量 得分 连击 评分、UI绘制、I2C屏幕驱动、成绩。
- Basys 3 FPGA：确定性硬件时序、100 MHz 时钟、Game Time、K1~K5采集与消抖、
  输入事件时间戳、SPI从机、音乐事件队列、8声部NCO方波。

## 硬件列表

- Raspberry Pi 4B-2G
- Digilent Basys 3 FPGA XC7A35T
- SSD1306 128×64 I2C 单色屏幕
- 自制5键小键盘 共阳
- 8个三线无源蜂鸣器

## 接线表

Pmod 分配详见 `fpga/constraints/basys3.xdc`：

| Pmod | 用途 |
|------|------|
| JA | 8 个蜂鸣器 Voice1~8 JA1-4 7-10|
| JB | K1~K5 输入 JB1-4 7|
| JC | Pi 与 FPGA SPI JC1：SCLK JC2：MOSI JC3：MISO JC4：CS |

Raspberry Pi 侧：SPI0：GPIO8-11、I2C1：GPIO2-3。

> 实际 FPGA 管脚号以 `fpga/constraints/basys3.xdc` 为准，不可 Python 中硬编码。

## 参数说明

```
python main.py [-play A|B|C|NONE [延迟ms]] [-S] [-SS] [-MS] [-simulate]
python main.py -playMusic <名称> [-pitch <fl|±N>] [-loop] [-simulate]
```

| 参数 | 取值 | 含义 |
|------|------|------|
| `-play` | `NONE`（默认） | 真实按键，血量归零即失败 |
| `-play` | `A` | 全 PURE 自动演奏 用于验证谱面与音频链路 不会死|
| `-play` | `B` | 模拟人手，默认 ±120 ms 随机偏移 不会死 |
| `-play B 80` | 数字 | 指定 `B` 模式的随机偏移为 ±80 ms|
| `-play` | `C` | 真实按键但不死|
| `-S` | — | 关卡内静音 标题/菜单/结算音乐不受影响 |
| `-SS` | — | 仅结算界面静音 |
| `-MS` | — | 标题音乐 与 菜单预览音乐静音 |
| `-simulate` | — | **桌面模拟运行**：不开 FPGA/屏幕，改用 pygame 窗口 与 方波合成 和 电脑键盘 |
| `-playMusic` | `<名称>` | **MIDI 播放器**：只播音乐，不进游戏流程，详见下节 |
| `-pitch` | `fl` 或 `±N` | 只与 `-playMusic` 同用：音高偏移（半音），`fl` 表示按 FL 导出规则补偿 |
| `-loop` | — | 只与 `-playMusic` 同用：播完从头循环，Ctrl+C 退出 |

示例：

```bash
python main.py                      # 真机：真实按键
python main.py -play A              # 真机：自动演奏验证
python main.py -play B 80 -S        # 真机：模拟人手 ±80ms，关卡内静音
python main.py -simulate            # 桌面：模拟运行 Windows 或 Linux
python main.py -simulate -play A    # 桌面：模拟运行 自动演奏
python main.py -playMusic testSong          # 真机：播放关卡曲目 testSong
python main.py -playMusic ToTheMilkyWay -pitch fl   # 真机：播放 mid/ 下的 MIDI
python main.py -playMusic "My Song" -loop   # 名称含空格：用双引号括起来
```

## MIDI 播放器（`-playMusic`）

用途：把一首 MIDI 直接送到 FPGA 的 8 路蜂鸣器播放，不进入游戏流程（无判定、无画面、
无血量），用于试听编曲、验证音高与声部。

```bash
python main.py -playMusic <名称> [-pitch fl|±N] [-loop] [-simulate]
```

**文件名查找顺序**

1. 先找关卡曲目：`song/<名称>/<名称>.mid`。
   命中则按关卡音乐的规则播放：只播音乐轨道（FL 通道 1~5，谱面轨与休息轨不出声），
   并施加标准的 FL 八度补偿（`CONFIG.MIDI.OCTAVE_SHIFT`，即 +12）。
2. 找不到关卡曲目，再找独立 MIDI：`mid/<名称>.mid`（根目录 `mid/` 文件夹）。
   命中则播放**全部轨道**，默认**不做音高偏移**。

名称可以带或不带 `.mid` 后缀，大小写不敏感。**名称含空格时要用双引号括起来**，
例如 `"My Song"`；不加引号会被 shell 拆成多个参数，程序会提示你补引号。
引号由 shell 剥离或原样传入都可以（程序会再剥一次，“ ” 这种全角引号同样识别）。

**音高偏移**

| 用法 | 关卡曲目（`song/`） | 独立 MIDI（`mid/`） |
|------|---------------------|---------------------|
| 不给 `-pitch` | +12（标准 FL 补偿） | 0（原样播放） |
| `-pitch fl` | +12 | +12（该文件由 FL Studio 导出） |
| `-pitch +12` / `-pitch -12` | 用给定值覆盖 | 用给定值覆盖 |

`-pitch` 后面必须给出取值，缺值直接报错；`-playMusic` 只接受 `-pitch` 与 `-loop`
两个附加参数，其余（`-play`、`-S`、`-SS`、`-MS` 等）一律报错退出；
`-pitch` / `-loop` 单独出现而不带 `-playMusic` 也会报错。
唯一的例外是 `-simulate`：它在 `-playMusic` 下表示"不开硬件、用桌面声卡试听"。

`-loop` 表示播完一遍后从头再来，按 Ctrl+C 退出。

播放时每 5 秒输出一行进度：

```
PlayMusic: song/testSong/testSong.mid [关卡曲目 仅音乐轨道]
PlayMusic: 音高偏移 +12 半音 音符 594 音频事件 574 时长 23.3s
PlayMusic:   5.0 / 23.3 s
```

时长统计到最后一个音符的自然收尾，播完自动退出，Ctrl+C 可随时中断。

## 桌面模拟运行（`-simulate`）

用途：在没有树莓派与 FPGA 的机器上跑完整游戏，便于调试判定、渲染与音乐衔接。

- **显示**：128×64 帧缓冲按 `CONFIG.SIM.SCALE` 放大，
  只在画面变化时重绘。
- **声音**：8 声部方波合成，按音频事件的 target/duration 起振与停止。
  采样率与声道数以音频设备**实际**打开的格式为准，
  启动日志里的 `Simulation audio: 22050 Hz, 2 ch` 就是实际值。
- **输入**：键盘边沿事件在取走时立即打上 game_tick 时间戳；
  主循环间隔 `CONFIG.SIM.POLL_INTERVAL_MS`，输入延迟在毫秒级。
- **时钟**：`time.monotonic()` 驱动，单位与 FPGA 一致，
  暂停/恢复/重玩的语义与固件相同。

默认键位（可在 `src/config.py` 的 `_Sim` 中修改）：

| 键 | 默认按键 | 说明 |
|----|----------|------|
| K1 | `D` | 轨道 1 与 菜单上翻 |
| K2 | `F` | 轨道 2 与 菜单确认 |
| K3 | `J` | 轨道 3 与 菜单确认 |
| K4 | `K` | 轨道 4 与 菜单下翻 |
| K5 | `Esc` | 长按暂停 与 菜单返回或退出 |

依赖：`pip install -r requirements-sim.txt`。未安装或无声卡时自动静音运行，
画面与判定仍正常。

> 模拟模式只在 `main.py` 的分支里被导入，树莓派运行路径不经过 `src/sim/`，
> 因此不会影响真机行为。

## 安装 Python 依赖

**Windows 开发机**：

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .[dev]
```

**Raspberry Pi**：

```bash
sudo raspi-config
# 可直接改 /boot/firmware/config.txt 加：dtparam=spi=on dtparam=i2c_arm=on，然后重启
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
pip install -e .[dev]
```

## 运行纯 Python 测试

```bash
pytest
```

纯 Python 核心逻辑 无需真实硬件即可测试，使用
`FakeFpgaLink` / `FakeDisplay` 替代硬件。

## 运行 FPGA 仿真

**一键跑全部 9 个测试台（需Vivado）：**

```powershell
.\fpga\scripts\run_sim.ps1              # 全部
.\fpga\scripts\run_sim.ps1 tb_demo_top  # 只跑全链路
```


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

开发期优先 JTAG：Vivado Hardware Manager 直接下载 `.bit`。
详见仓库中的 `build_fpga.bat` 与 `program_fpga.bat`。

## 默认 SPI / I2C 参数

- SPI：Mode 0，bring-up 速率 2 MHz。
- I2C：地址/时钟在 `src/config.py` 中配置，启动自检时探测。

## 故障排查

问题定位主要依靠终端日志输出 与 `tests/` 下的用例。日志级别可在 `src/game_log.py` 中调整。

