"""Text-only NemoChonk Nano Preview. All sizes in bytes unless named otherwise."""
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / 'nano-config.json').read_text())
D = CFG['dim']
V = CFG['vocab_size']
M = CFG['moe']
E, K = M['num_experts'], M['num_experts_per_tok']
L, F = M['expert_latent_dim'], M['expert_hidden_dim']
A, G = CFG['dsa'], CFG['gdp']
H, Q, Z, R = G['n_qk_heads'], G['qk_head_dim'], G['v_head_dim'], G['num_householder']
NH, HD = CFG['n_heads'], CFG['head_dim']
IH, ID, TOP = A['n_heads'], A['head_dim'], A['topk']
DENSE = CFG['hidden_dim']
CONV = H*(Q + R*(Q+Z))
GIB = 1 << 30
# An attention operator is optionally followed by a feed-forward operator.
LAYERS = []
for letter in CFG['hybrid_layer_pattern']:
    if letter in 'M*':
        LAYERS.append([letter, ''])
    else:
        assert letter in '-E' and LAYERS[-1][1] == ''
        LAYERS[-1][1] = letter
assert len(LAYERS)==40 and sum(x=='E' for _,x in LAYERS)==28
BLOCKS = {'iq1_s':(256,50), 'iq2_xxs':(256,66), 'iq3_xxs':(256,98),
          'mxfp4':(32,17), 'q4_0':(32,18), 'q8_0':(32,34)}
# Explicit mixes. Each profile is a hypothetical packing, independent of any download.
MIXES = {
    'iq1': ('iq1_s','q4_0','q8_0'),
    'iq2h': ('iq2_xxs','q4_0','q4_0'),
    'iq2': ('iq2_xxs','q4_0','q8_0'),
    'iq3': ('iq3_xxs','q4_0','q8_0'),
    'mx4': ('mxfp4','q8_0','q8_0'),
}
def packed(n, kind):
    block, size = BLOCKS[kind]
    if n % block:
        raise ValueError('Unaligned weight count')
    return n//block * size
