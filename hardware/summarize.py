"""Tabulate out-of-context primitive counts and the baseline event comparison."""
import json
from pathlib import Path
from collections import Counter

def read(p):
    return json.loads(Path(p).read_text())

total=Counter()
def show(name,c):
    lut=sum(c['LUT'+str(i)] for i in range(1,7))
    ff=sum(c[k] for k in c if k.startswith("FD"))
    print(f"{name:<16} {c['DSP48E2']:6}  {lut:6}  {ff:6}  {c['RAMB36E2']:5}  {c['RAM128X1S']:10}  {c['RAM64M8']:8}  {c['SRL16E']:6}")

print("Independent Yosys synth_xilinx xcup mappings, no placement, routing or timing.")
print("Module            DSP48E2   LUTs      FF  BRAM36   RAM128X1S   RAM64M8  SRL16E")
for name in ('iq2_dot256','gdp_tile','sparse_topk'):
    c=Counter(read(f'results/{name}.json')['design']['num_cells_by_type'])
    show(name,c)
    total.update(c)
show('Sum of blocks',total)
print("LUT figure is only the sum of LUT1 to LUT6 primitives. It excludes LUT RAM and shift registers.")
print("DSP primitives in these blocks:",total['DSP48E2'],"of 360 on ZU3EG. Integration costs are unknown.")
base=read('reference.json')
old=base['repeated_event']['args']['cycles']
tile=128+3*(128+2+128)+128+1
new=tile*4*24
print(f"\nGDP state core per layer, one 16-column engine, no stalls: {tile} x 4 x 24 = {new:,} cycles.")
print(f"Simulator state + convolution allowance: {old:,} cycles. Ratio for this design: {new/old:.2f}x.")
print("Selector, from first input through done, no stalls: 19N+19 cycles, or",19*4096+19,"and",19*512+19)
print("\nSimulator values for the video (separate from the RTL). 4,096 context positions, 2 GiB reserve.")
for c in base['cases']:
    assert c['context']==4096 and c['reserve_gib']==2
    assert c['required_bytes']+c['spare_bytes']==c['board']*2**30
    assert c['fit']==(c['spare_bytes']>=0)
    print(f"{c['mix']}  {c['board']} GiB: {c['required_bytes']/2**30:.2f} GiB required, {c['spare_bytes']/2**30:+.2f} GiB left.")
