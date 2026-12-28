"""Emit the eight unsigned magnitudes of each GGML IQ2_XXS grid entry."""
from pathlib import Path
b = bytes.fromhex(Path("../vendor/iq2.hex").read_text())
assert len(b) == 256*8+128
assert all(b[2048+i] == (i | ((i.bit_count() & 1) << 7)) for i in range(128))
assert set(b[:2048]) == {8,25,43}
Path("rtl/grid.mem").write_text("".join(b[i:i+8][::-1].hex()+"\n" for i in range(0,2048,8)))
