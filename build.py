"""Write the offline interface using the exact same event inventory as the CLI."""
from base64 import b64encode
from collections import Counter
import json
from design import HERE,MIXES
from simulate import workload,inventory,BOARDS,CLOCK,LAUNCH,PHASES

def generate():
    data={'boards':BOARDS,'clock':CLOCK,'launch':LAUNCH,'phases':PHASES,'sets':{}}
    for mix in MIXES:
        data['sets'][mix]={}
        for ctx in (363,1024,4096,16384,32768,131072,524288):
            c,state,read,experts=inventory(mix,ctx)
            groups=Counter((j.phase,j.group,j.traffic,j.macs,j.unpack,j.tiles)
                           for j in workload(mix,ctx) if j.traffic)
            data['sets'][mix][ctx]={'cap':c,'cache':state,'read':read,'experts':experts,
                                    'jobs':[[*key,n] for key,n in groups.items()]}
    html=(HERE/'template.html').read_text()
    # Keep the simulator portable. Neither the fonts nor the photo require network access.
    assets=HERE/'assets'
    for token in ('/*DATA*/','/*TYPE*/','{{DEMO}}'):
        assert html.count(token)==1, token
    html=html.replace('/*TYPE*/',(assets/'typography.css').read_text(encoding='utf-8'))
    photo=b64encode((assets/'hummingbird-demo.jpg').read_bytes()).decode('ascii')
    html=html.replace('{{DEMO}}','data:image/jpeg;base64,'+photo)
    html=html.replace('/*DATA*/',json.dumps(data,separators=(',',':')))
    (HERE/'docs').mkdir(exist_ok=True)
    (HERE/'docs/index.html').write_text(html, encoding='utf-8')
if __name__=='__main__':generate()
