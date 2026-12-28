"""Map the processor-facing version including framing and two read paths."""
from pathlib import Path
from pyosys import libyosys as ys
d=ys.Design()
sources='input/gdp_tile.sv input/sparse_topk.sv rtl/group32.sv rtl/matrix.sv rtl/nano_core.sv rtl/burst_read.sv rtl/nano_soc.sv rtl/nano_link.sv'
ys.run_pass(f'read_verilog -sv {sources}; chparam -set W 16 nano_link; synth_xilinx -family xcup -top nano_link -noiopad -noclkbuf; check -assert; tee -o logs/wide.json stat -json',d)
p=Path('logs/wide.json')
p.write_text(p.read_text().strip()+'\n')
