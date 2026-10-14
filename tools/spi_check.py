import spidev
s = spidev.SpiDev()
s.open(0, 0)
print("bits_per_word =", s.bits_per_word)
print("max_speed_hz =", s.max_speed_hz)
print("mode =", s.mode)
print("lsbfirst =", s.lsbfirst)
s.close()
