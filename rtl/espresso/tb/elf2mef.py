#!/usr/bin/env python3
"""elf2mef.py PROG.elf OUTDIR: write rom.mef (non-DRAM space, physical 0x0000_0000, 8 KB) and dram.0.mef /
dram.1.mef (DRAM at 0x0800_0000; even and odd bytes) from the ELF's loadable segments, for the Anachron system test
bench. Address bits 31..28 (wait states) are ignored, as on the bus. Unused bytes are 00.

The system's DRAM model (fpga_system.py, Dram; see gen_system.py) indexes its array with the row and column it
latched, {row[8:0], col[8:0]}; with the bus's address multiplexing (docs/cpu_espresso/memory.rst, "Address multiplexing") that is word-address bits
{17, 15..8, 16, 7..0}, not the linear word address, so the images are laid out that way. With the reset value of
bus_if_cfg_reg (bank size 0) word-address bit 16 selects the bank: the first 128 KB are bank A (n_ras_a), the next
128 KB bank B. The system's DRAM is connected to one of them (bank A, or bank B in the split-bus bench); the same
image serves both, since the bank bit is part of the index."""
import struct, sys, os
ROM_BASE, ROM_SIZE = 0x0000_0000, 8 * 1024        # the board's ROM (the ISS models 64 KB)
RAM_BASE, RAM_SIZE = 0x0800_0000, 256 * 1024       # banks A and B at the default bank size (the ISS models 1 MB)
LANE_ENTRIES = 1 << 18                               # the model's array, per byte lane

def dram_index(word):
    """The DRAM model's array index of a word address (relative to the DRAM base)."""
    b = lambda n: (word >> n) & 1
    return (b(17) << 17) | (((word >> 8) & 0xff) << 9) | (b(16) << 8) | (word & 0xff)

def segments(path):
    d = open(path, "rb").read()
    assert d[:4] == b"\x7fELF" and d[4] == 1 and d[5] == 1, "32-bit little-endian ELF expected"
    phoff, = struct.unpack_from("<I", d, 28)
    phentsize, phnum = struct.unpack_from("<HH", d, 42)
    for i in range(phnum):
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, _, _ = struct.unpack_from("<8I", d, phoff + i * phentsize)
        if p_type == 1 and p_filesz:
            yield p_paddr, d[p_offset:p_offset + p_filesz]

def main():
    elf, out = sys.argv[1:3]
    rom, ram = bytearray(ROM_SIZE), bytearray(RAM_SIZE)
    for addr, data in segments(elf):
        a = addr & 0x0fff_ffff
        if ROM_BASE <= a and a + len(data) <= ROM_BASE + ROM_SIZE:
            rom[a - ROM_BASE:a - ROM_BASE + len(data)] = data
        elif RAM_BASE <= a and a + len(data) <= RAM_BASE + RAM_SIZE:
            ram[a - RAM_BASE:a - RAM_BASE + len(data)] = data
        else:
            sys.exit("segment at 0x%08x (%d bytes) is outside ROM and DRAM" % (addr, len(data)))
    os.makedirs(out, exist_ok=True)
    def write(name, b):
        open(os.path.join(out, name), "w").write("".join("%02x\n" % x for x in b))
    write("rom.mef", rom)
    lanes = [bytearray(LANE_ENTRIES), bytearray(LANE_ENTRIES)]
    for off in range(RAM_SIZE):
        if ram[off]:
            lanes[off & 1][dram_index(off >> 1)] = ram[off]
    write("dram.0.mef", lanes[0])
    write("dram.1.mef", lanes[1])

if __name__ == "__main__":
    main()
