"""Explore a proposed board under stated assumptions. Uses stored simulated cycles only."""
import argparse,json,math
from pathlib import Path
def estimate(gib,mhz,disk,tokens,overhead,chip,module,extras,target):
    d=json.loads((Path(__file__).resolve().parent/'logs'/'summary.json').read_text())
    design='wide' if gib==24 else 'resident-wide'
    c=d['runs'][design]['cycles']
    commands=1156
    compute=c/(mhz*1000)
    payload=d['storage']['staged_step_bytes'] if gib==24 else 0
    reads=payload/(disk*1000) if payload else 0
    dispatch=commands*overhead/1000
    remaining=1000/tokens-compute-reads-dispatch
    terms=sum(d['cpu'].values())
    price_no_ram_or_fpga=72+extras
    return dict(ram_gib=gib,assumed_clock_MHz=mhz,target_tokens_per_s=tokens,assumed_effective_MB_per_s=disk if payload else None,
        simulated_matrix_cycles=c,matrix_ms=round(compute,4),serialized_storage_ms=round(reads,4),
        extra_dispatch_ms=round(dispatch,4),remaining_ms=round(remaining,4),
        minimum_host_GMAC_per_s_for_counted_terms=round(terms/(remaining*1e6),4) if remaining>0 else None,
        hard_minimum_MHz_for_serial_path=d['floor'][design]['cycles']*tokens/1e6,
        proposed_budget_usd=target,fpga_and_module_ceiling_usd=round(target-price_no_ram_or_fpga,2),
        conditional_board_cost_usd=round(chip+module+price_no_ram_or_fpga,2) if chip is not None and module is not None else None,
        extra_cost_usd=extras)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gib',type=int,choices=[24,40],default=24)
    for flag,default,detail in [('mhz',200,'core clock'),('disk',500,'effective storage throughput in decimal MB/s'),
                ('tokens',1,'target tokens per second'),('overhead',0,'extra CPU dispatch microseconds per matrix command'),
                ('chip',None,'assumed chip price in US dollars'),('module',None,'SO-DIMM price in US dollars'),
                ('extras',0,'extra costs beyond the fixed $72, chip and module'),('target',300,'parts target in US dollars')]:
        p.add_argument('--'+flag,type=float,default=default,help=detail)
    a=p.parse_args()
    if any(not math.isfinite(x) or x<0 for x in vars(a).values() if x is not None):p.error('Use finite nonnegative inputs.')
    if min(a.mhz,a.tokens)<=0 or (a.gib==24 and a.disk<=0):p.error('Choose a positive clock, throughput and target rate.')
    if a.module is None and a.gib==24:a.module=33
    r=estimate(**vars(a))
    print(json.dumps(r,indent=2))
    print('Serial sensitivity calculation. Remaining time must cover CPU work and all other uncounted costs.')
    print('Hardware clocks, storage, power and model quality are unmeasured. The $72 balance uses paper batch assumptions.')
if __name__=='__main__':main()
