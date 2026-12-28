"""Stress exact accumulation and blocking at the 12,288-wide limit of the packet engine."""
from link import Link,n,np
def check(bits):
    bound=2**(bits-1)
    engine=Link(bits)
    width,rows=12288,32
    grid=int(np.argmax(n.GRID.sum(axis=1)))
    assert int(n.GRID.max())==43
    worst=width*bound*int(n.GRID.max())*31*65504*2**27//8
    assert worst<2**79
    checked=0
    for fmt in ('iq2_xxs','q8_0','q4_0'):
        quant,nbytes=n.BLOCKS[fmt]
        b=np.zeros((width*rows//quant,nbytes),np.uint8)
        if fmt=='iq2_xxs':
            q=np.full((8,8),255,dtype=np.uint8)
            q[:,:4]=grid
            b[:,2:]=q.ravel()
        elif fmt=='q8_0': b[:,2:]=128
        for code in [0x7bff,0xfbff,1,0x8001,0x03ff,0x0400]:
            b[:,0]=code&255
            b[:,1]=code>>8
            for lim in [-bound,bound-1]:
                a=np.full(width,lim,np.int16)
                engine.lib.configure(1,2**40-b.nbytes,1)
                outputs=engine.gemv(fmt,b,a)
                # Identical blocks have exact FP64 sums here.
                ref=n.unpack(b[:width//quant],fmt).sum(dtype=np.float64)*lim
                assert (outputs==ref).all() and np.isfinite(outputs).all() and ref!=0
                checked+=rows
    engine.close()
    print('PASS',bits,'bits,',checked,'extreme rows across three formats, signed half scales and both input limits.')
    print('Absolute scaled sum bound as a fraction of 2**79',worst/(2**79))
if __name__=='__main__':
    check(12)
    check(16)
