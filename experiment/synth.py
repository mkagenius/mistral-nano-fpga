"""One integrated top per synthesis, with no IO pads, part or clock constraints."""
from pathlib import Path
import sys,json
from pyosys import libyosys as ys

r=int(sys.argv[1])
assert r in (1,2,4)
d=ys.Design()
sources='input/gdp_tile.sv input/sparse_topk.sv rtl/group32.sv rtl/matrix.sv rtl/nano_core.sv'
ys.run_pass(f'read_verilog -sv {sources}; chparam -set R {r} nano_core; synth_xilinx -family xcup -top nano_core -noiopad -noclkbuf; check -assert; tee -o logs/core{r}.json stat -json',d)
p=Path(f'logs/core{r}.json')
p.write_text(p.read_text().strip()+'\n')
