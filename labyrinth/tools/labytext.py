import sys
sys.path.insert(0, __file__.rsplit('/',1)[0])
from msxchars import dec

def map_char(c, mode):
    c |= 0x80
    if mode == 0: return c
    if c == 0xa6: return 0x86
    if c & 0x40:
        return c if c in (0xde, 0xdf) else c | 0x20
    if c & 0x10: return c & ~0x20
    if c & 0x08: return c & ~0x20
    return c

def decode(d, i, maxlen=600):
    """decode string at offset i; returns (text, end) or None"""
    out = []; mode = 0; j = i
    while j < len(d) and j - i < maxlen:
        b = d[j]
        if b == 0x23: return ''.join(out), j + 1
        if b == 0x24: mode = 0; j += 1; continue
        if b == 0x5c: mode = 1; j += 1; continue
        if b == 0x25: out.append('⏎'); j += 1; continue
        if b == 0x22:
            j += 1; out.append(dec(d[j]) or '{%02x}' % d[j]); j += 1; continue
        if b < 0x20: return None
        ch = dec(map_char(b, mode))
        if ch is None: ch = '{%02x}' % map_char(b, mode)
        out.append(' ' if map_char(b,mode) == 0xa0 else ch); j += 1
    return None
