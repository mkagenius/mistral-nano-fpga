"""Map the integrated reader, reply FIFO and 128-lane compute top."""
from pathlib import Path
from pyosys import libyosys as ys
d=ys.Design()
sources='input/gdp_tile.sv input/sparse_topk.sv rtl/group32.sv rtl/matrix.sv rtl/nano_core.sv rtl/burst_read.sv rtl/nano_soc.sv'
ys.run_pass(f'read_verilog -sv {sources}; synth_xilinx -family xcup -top nano_soc -noiopad -noclkbuf; check -assert; tee -o logs/system.json stat -json',d)
p=Path('logs/system.json')
p.write_text(p.read_text().strip()+'\n')
