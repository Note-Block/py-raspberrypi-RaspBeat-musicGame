# 生成 note_frequency_rom 的初始化文件 note_phase_inc.mem
# phase_inc = round(2^32 * 440 * 2^((n-69)/12) / 100e6)
import math

PHASE_W = 32
CLK_HZ = 100_000_000
A4 = 440.0


def note_freq(n: int) -> float:
    return A4 * (2.0 ** ((n - 69) / 12.0))


def main() -> None:
    lines = []
    for n in range(128):
        f = note_freq(n)
        inc = round((2 ** PHASE_W) * f / CLK_HZ)
        lines.append(f"{inc:08X}")
    with open("fpga/src/audio/note_phase_inc.mem", "w") as fp:
        fp.write("\n".join(lines) + "\n")
    print("written fpga/src/audio/note_phase_inc.mem")


if __name__ == "__main__":
    main()
