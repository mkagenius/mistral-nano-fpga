"""Optional local cross-check of 24,576 blocks against the GGML scalar functions."""
import ctypes as ct
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from numeric import make_blocks, unpack, np
from design import HERE, BLOCKS

def verify(lib):
    count=0
    rng=np.random.default_rng(111)
    for fmt in ['iq2_xxs','q4_0','q8_0','mxfp4','iq1_s','iq3_xxs']:
        n=4096
        raw=make_blocks(rng,n,fmt,3072)
        if fmt=='mxfp4':
            raw[:,0]=rng.integers(110,132,n)
        else:
            raw[:,:2]=(rng.standard_normal(n)*0.002).astype('<f2').view('uint8').reshape(n,2)
        size=BLOCKS[fmt][0]*n
        expected=np.zeros(size,'f')
        f=getattr(lib,'dequantize_row_'+fmt)
        f.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_int64]
        f.restype=None
        f(raw.ctypes.data,expected.ctypes.data,size)
        actual=unpack(raw,fmt).ravel()
        np.testing.assert_array_equal(expected,actual)
        print(f'{fmt:10} {size:9,d} values matched')
        count+=size
    print(f'All {count:,} values matched.')

if __name__=='__main__':
    if sys.byteorder!='little': raise SystemExit('This reference runner requires a little-endian host.')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'reference.so'
        flags=['-dynamiclib'] if sys.platform=='darwin' else ['-shared','-fPIC']
        subprocess.run([os.environ.get('CXX','c++'),'-O2','-std=c++17',*flags,
                        str(HERE/'vendor/decoder_reference.cc'),'-o',str(path)],check=True)
        verify(ct.CDLL(str(path)))
