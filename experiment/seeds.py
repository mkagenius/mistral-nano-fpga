"""Test numerical sensitivity across independent random full-shape steps on CPU.
The FP32 baseline uses the same *weights* as the two activation quantizers.
There are no labels and this is not an accuracy eval.
"""
from precision import Oracle,Path,json,np,time
import sys

def check_seed(seed):
    t=time.monotonic()
    result={}
    for name in ['fp32','activations','wide']:
        if seed==7:
            step_data=json.load(open(f'build/aligned-{name}.json'))
            v=np.load(f'build/aligned-{name}.npy').astype(np.float64)
        else:
            trial=Oracle(name)
            trial.seed=seed
            step_data=trial.run()
            v=trial.logits.astype(np.float64)
        if name=='fp32':
            baseline=step_data
            y=v
        matches=sum(len(set(vs)&set(step_data['routes'][k])) for k,vs in baseline['routes'].items())
        assert len(step_data['routes'])==28
        cosine=float(y@v/(np.linalg.norm(y)*np.linalg.norm(v)))
        result[name]=dict(shared_expert_slots=matches,cosine=cosine,argmax=step_data['argmax'],
                          same_top_id=step_data['argmax']==baseline['argmax'])
        print(seed,name,matches,round(cosine,7),step_data['argmax'],round(time.monotonic()-t,1),flush=True)
    Path(f'build/seed-{seed}.json').write_text(json.dumps(result,indent=1)+'\n')

def collect():
    data={str(i):json.load(open(f'build/seed-{i}.json')) for i in range(7,12)}
    for k in ('activations','wide'):
        print(k,'out of 1400 slots',sum(v[k]['shared_expert_slots'] for v in data.values()),
              'same argmax',sum(v[k]['same_top_id'] for v in data.values()),'of 5')
    Path('logs/seeds.json').write_text(json.dumps(data,indent=1)+'\n')
if __name__=='__main__':
    if sys.argv[1]=='collect':collect()
    else:check_seed(int(sys.argv[1]))
