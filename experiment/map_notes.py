"""Record distinct mapping diagnostics. Remove paths local to the build machine."""
import re
from pathlib import Path
out=[]
for name in ('synth1','synth2','synth4','soc','link','wide'):
    lines=Path('build/'+name+'.log').read_text().splitlines()
    ok=[q for q in lines if 'Found and reported' in q]
    assert ok and all(' 0 problems.' in q for q in ok)
    warnings=set()
    for line in lines:
        if 'warning:' not in line.lower(): continue
        warnings.add(re.sub(r'[^ (]*?/pyosys/share/', '<pyosys>/share/',line))
    out.extend([name,f'{len(ok)} checks found zero structural problems.',*sorted(warnings),''])
Path('logs/warnings.txt').write_text('\n'.join(out)+'\n')
