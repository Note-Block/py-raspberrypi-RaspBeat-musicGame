"""Windows / Linux 桌面模拟（-simulate）。

本包只在 main.py 传入 -simulate 时被导入，树莓派运行路径完全不经过这里，
因此不会影响真机行为。

组成：
- sim_fpga.RealtimeFpgaLink：用 time.monotonic() 驱动 game_tick 的 FpgaLink 实现，
  键盘输入来自 pygame 事件队列（边沿事件到达即打时间戳）。
- sim_display.PygameDisplay：把 128×64 单色帧缓冲放大到窗口（默认 1024×512）。
- sim_audio.SquareWaveSynth：8 声部方波合成，按 audio event 的 target/duration 起振与停止。
- app.create_sim_backend：按 CONFIG.SIM 组装上述三者。
"""
