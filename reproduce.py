"""Recompute the published evidence locally. Never contacts GitHub or edits saved results."""
import argparse
import csv
import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
import numpy as np
from design import HERE, MIXES, GIB
from simulate import Spec, run, sweep, tracefile

def call(argv):
    cp = subprocess.run(argv, cwd=HERE, text=True, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT)
    if cp.returncode:
        print(cp.stdout)
        cp.check_returncode()
    return cp.stdout

def read_rows(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full',action='store_true',
                        help='Also stream all five synthetic forward passes on the CPU')
    opt=parser.parse_args()
    print(f'Python {platform.python_version()} / NumPy {np.__version__} / {platform.machine()}')
    print('Single synthetic decode step, 4,095 prior tokens, seed 7. No trained weights.')
    paths=HERE/'results'
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        sweep(tmp/'scenarios.csv')
        a=read_rows(paths/'scenarios.csv')
        b=read_rows(tmp/'scenarios.csv')
        if len(a)!=450 or a!=b: raise RuntimeError('Scenario CSV mismatch')
        print('PASS  All 450 CSV rows reproduced')
        tracefile(Spec(),tmp/'trace.json')
        trace=json.loads((tmp/'trace.json').read_text())
        if trace!=json.loads((paths/'trace.json').read_text()): raise RuntimeError('Trace mismatch')
        print(f'PASS  {len(trace["traceEvents"]):,} consecutive trace events reproduced')
        t=call([sys.executable,'-m','unittest','-v'])
        print(t.partition('----')[0].strip())
        print(call([sys.executable,'verify_decoders.py']).strip())
        print(call(['node','test_interface.cjs']).strip())
        print('mix     board   total GiB    bytes/token        cycles     tok/s')
        for m in ('iq1','iq2','iq2h','iq3','mx4'):
            board={'iq1':24,'mx4':64}.get(m,40)
            o,_=run(Spec(m,board))
            print(f"{m:<6}  {board:>4}    {o['required_bytes']/GIB:>8.3f}  {o['traffic_bytes']:>13,}   {o['cycles']:>11,}    {o['tps']:>5.2f}")
        if opt.full:
            for m in MIXES:
                dest=tmp/(m+'.json')
                call([sys.executable,'numeric.py','--mix',m,'--past','4095','--seed','7','--output',str(dest)])
                actual=json.loads(dest.read_text())
                saved=json.loads((paths/dest.name).read_text())
                # Borderline top-k scores can change ordering on a different BLAS.
                # Validate the tensor traffic independently from the exact record match.
                for field in ('n_logits','mix','sublayers','attention_blocks','seed','past','matrix_bytes_by_format','bytes_read'):
                    if actual[field]!=saved[field]: raise RuntimeError(f'{m} diverged in {field}')
                routes=actual['routes']
                if len(routes)!=28 or any(len(set(ids))!=10 for ids in routes.values()):
                    raise RuntimeError(f'{m} routing failure')
                if not (np.isfinite(actual['activation_rms']).all() and np.isfinite(actual['logits_rms'])):
                    raise RuntimeError(f'{m} nonfinite activations')
                same='identical log' if actual==saved else 'same traffic, numerical log differs'
                print(f"PASS  {m:<5}  {actual['n_logits']:,} logits   {actual['bytes_read']:,} matrix bytes   {same}",flush=True)
    print('PASS  Validation finished. Timing remains an analytical projection.')

if __name__=='__main__': main()
