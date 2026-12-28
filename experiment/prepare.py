"""Prepare the experiment against an unmodified copy of the public simulator."""
import sys
import shutil
from pathlib import Path
from hashlib import sha256

base = Path(sys.argv[1]).resolve()
root = Path(__file__).resolve().parent
manifest = {
    "vendor/iq1and3.hex": "7d1287b42a2091765e329f257c60157c1713a5cdb5d5226069f048734c770629",
    "vendor/iq2.hex": "754f62bb248f44304f05e04a2688b5fd59e275227dc76bb6c3e7ae9dd318ea75",
    "numeric.py": "2979a6f3a4a46477460de6ed0186b6db3381cf27bb605f4187b9547d1d87943f",
    "hardware/rtl/gdp_tile.sv": "81a26dc4e2e80ee2bf3b078ca52e25fae1549adc118314810793cc578704eda8",
    "hardware/rtl/sparse_topk.sv": "c721d24464980e74fe9780627397c795316061b49e79ad2c419951f760c75c25",
    "hardware/rtl/grid.mem": "bb558ad5e9b3f42202ced5e4ac2a153f7961089ee6f9434efe947b5d0a40c136",
    "vendor/decoder_reference.cc": "11941f20bd707c7e927b2baf8fe61df7c84fab0e492764e3ddc0d60c6a5f10e0",
    "vendor/ggml-LICENSE.txt": "4d11698b69332215006f1f3a2d220fdd9d12d8c1c246b13f4e8de14805b29e72",
    "design.py": "e2c6ec617bdbd6067404484616ec16cc01cd899bdf49ba1f0513610cba01add1",
    "simulate.py": "872264d2e4cb8a1277b51c66db339657c164c46bdd5bb9137a049f997f302198",
    "nano-config.json": "93fb771277420bf0cef14bb776192381807bb9e4212e119ce5a3331a79b75715",
}
(root/'input').mkdir(exist_ok=True)
for rel, digest in manifest.items():
    path=base/rel
    if sha256(path.read_bytes()).hexdigest()!=digest:
        raise SystemExit(f"Source changed: {path}. Use revision f38e86ef19fbba2f9aa2fd16666cd88c1d75834a")
    dest = (root/'rtl' if path.name=='grid.mem' else root/'input')/path.name
    if rel.endswith('.hex'):
        dest=root/'input'/rel
        dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(path,dest)
print('PASS 11 original inputs verified and staged')
