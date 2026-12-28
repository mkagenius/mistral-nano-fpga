"""Out-of-context mapping. Run from this directory. No part, clock or pin constraints."""
import sys
from pathlib import Path
from pyosys import libyosys as ys
top = sys.argv[1]
assert top in ('iq2_dot256', 'gdp_tile','sparse_topk')
d = ys.Design()
ys.run_pass(f"read_verilog -sv rtl/{top}.sv; synth_xilinx -family xcup -top {top} -noiopad -noclkbuf; check -assert; tee -o results/{top}.json stat -json", d)

# Yosys writes an extra empty line at EOF. Keep the checked-in reports diffable.
report = Path("results") / f"{top}.json"
report.write_text(report.read_text().rstrip() + "\n")
