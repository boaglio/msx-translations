#!/usr/bin/env python3
"""Build the English Labyrinth ROM + IPS patch.

usage: python3 -I tools/build.py <original_jp.rom> <translation.txt> <out.rom> <out.ips>

How it works
- Dialog text is printed by the routine at 0x5A06 (bank 0, fixed), with HL
  pointing into text bank 0x0C mapped at 0xA000 (RAM shadow of that slot: 0xD8D0).
- We hook 0x5A06: if bank 0x0C is mapped, look HL up in a table in new bank 0x20.
  Found -> map the bank holding the English string, print it in a new ASCII mode
  (B=2), then return HL = original string end, so game logic is unaffected.
  Not found -> original Japanese routine.
- In ASCII mode the per-character conversion (set 7,a / kana mapping) is skipped.
- The fixed-width menu tables (plain MSX codes) are rewritten in place.
- ROM grows from 256 KB to 512 KB (Konami mapper, banks 0x20+ are new).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from labytext import decode

MAXLINE = 30
NEWBANK = 0x20
TEXTBANK = 0x0C
BANKSZ = 0x2000

HOOK = 0x5F70          # free space at end of bank 0 (ROM 0x1F70-0x1FFF is zero)

def asm_hook():
    """hand-assembled Z80; returns bytes placed at HOOK, plus CHR address"""
    c = bytearray()
    lab = {}; fix = []
    def emit(*b): c.extend(b)
    def here(): return HOOK + len(c)
    def jr(op, name): emit(op, 0); fix.append((len(c) - 1, name))
    def st_bank():  # ld (D8D0),a ; ld (A000),a
        emit(0x32, 0xD0, 0xD8, 0x32, 0x00, 0xA0)
    emit(0x32, 0xE9, 0xF3)            # ld (F3E9),a
    emit(0x3A, 0xD0, 0xD8)            # ld a,(D8D0)
    emit(0xFE, TEXTBANK)              # cp 0Ch
    emit(0xC2, 0x09, 0x5A)            # jp nz,5A09
    emit(0xC5)                        # push bc
    emit(0xEB)                        # ex de,hl   (DE = key)
    emit(0x3E, NEWBANK); st_bank()
    emit(0x21, 0x00, 0xA0)            # ld hl,A000
    lab['LP'] = here()
    emit(0x7E, 0x23, 0x4F, 0x7E, 0x23)  # ld a,(hl) inc hl ld c,a ld a,(hl) inc hl
    emit(0xB7); jr(0x28, 'MISS')      # or a ; jr z,MISS
    emit(0xBA); jr(0x20, 'NX')        # cp d ; jr nz,NX
    emit(0x79, 0xBB); jr(0x28, 'FOUND')  # ld a,c ; cp e ; jr z,FOUND
    lab['NX'] = here()
    emit(0x01, 0x05, 0x00, 0x09); jr(0x18, 'LP')  # ld bc,5 ; add hl,bc ; jr LP
    lab['MISS'] = here()
    emit(0x3E, TEXTBANK); st_bank()
    emit(0xEB, 0xC1, 0xC3, 0x09, 0x5A)  # ex de,hl ; pop bc ; jp 5A09
    lab['FOUND'] = here()
    emit(0x5E, 0x23, 0x56, 0x23)      # de = new ptr
    emit(0x7E, 0x23)                  # a = bank
    emit(0x4E, 0x23, 0x46, 0xC5)      # bc = old end ; push bc
    st_bank()
    emit(0xEB, 0x06, 0x02)            # ex de,hl ; ld b,2
    emit(0xCD, 0x09, 0x5A)            # call 5A09
    emit(0xE1)                        # pop hl (old end)
    emit(0x3E, TEXTBANK); st_bank()
    emit(0xC1, 0xC9)                  # pop bc ; ret
    lab['CHR'] = here()
    emit(0x4F, 0x78, 0xFE, 0x02, 0x79)  # ld c,a ld a,b cp 2 ld a,c
    jr(0x28, 'ASC')
    emit(0xCB, 0xFF, 0x4F, 0xC9)      # set 7,a ; ld c,a ; ret
    lab['ASC'] = here()
    emit(0x33, 0x33, 0xC3, 0x7A, 0x5A)  # inc sp x2 ; jp 5A7A
    for pos, name in fix:
        rel = lab[name] - (HOOK + pos + 1)
        assert -128 <= rel <= 127
        c[pos] = rel & 0xFF
    return bytes(c), lab['CHR']

# fixed-width menu slots: (rom offset, size incl. padding, english)
MENU11 = 0x19d90
MENU_WORDS = {
    1: 'OPEN', 2: 'ASK', 3: 'HIT', 4: 'CLOSE', 5: 'INSULT', 6: 'PRAISE', 7: 'CALL',
    8: 'GIVE', 9: 'PUT IN', 10: 'DROP', 11: 'EAT', 12: 'THROW', 13: 'USE',
    14: 'ITEMS', 15: 'TAKE', 16: 'TIME', 17: 'SAVE', 18: 'LOAD',
    20: 'ALPH', 21: 'ROCK', 22: 'WALL', 23: 'GOBLIN', 24: 'DIDYMUS', 25: 'DOOR',
    26: 'KNOCKER', 27: 'JARETH', 28: 'FIREY', 29: 'HOGGLE', 30: 'RALPH', 31: 'LUDO',
    32: 'WISEMAN',
    34: 'LEG', 35: 'HEAD', 36: 'STONE', 37: 'BOARD', 38: 'KEY', 39: 'CRYST.BALL',
    40: 'COLOGNE', 41: '1 CENT', 42: '25 CENTS', 43: '1 DOLLAR', 44: 'TICKET',
    45: 'HAND', 46: 'SCISSORS', 47: 'VIDEO CAM', 48: 'BRACELET', 49: 'HELMET',
    50: 'POPCORN', 51: 'LOG', 52: 'PEACH', 53: 'RING', 54: 'RULEBOOK',
}
MENU16 = {  # Jareth's final questions
    0x19d10: 'MORE POWER', 0x19d20: 'MORE WISDOM', 0x19d30: 'MORE STRENGTH',
    0x19d50: 'YOU HAVE IT', 0x19d60: 'YOU LACK IT', 0x19d70: 'YOU LOST IT',
}

def put_field(rom, off, size, text, maxlen):
    assert len(text) <= maxlen, text
    b = text.encode('ascii')
    rom[off:off + size] = b + bytes(size - len(b))

def load_tr(path):
    tr = {}
    for ln in open(path, encoding='utf-8'):
        ln = ln.rstrip('\n')
        if not ln or ln.startswith('#'): continue
        k, v = ln.split('|', 1)
        tr[int(k, 16)] = v
    return tr

def encode(addr, s):
    for ch in '#$\\"':
        if ch in s: raise SystemExit(f'{addr:04x}: forbidden char {ch!r}')
    for line in s.split('%'):
        if len(line) > MAXLINE: raise SystemExit(f'{addr:04x}: line too long ({len(line)}): {line}')
    b = s.encode('ascii')
    return b + b'#'

def ips(orig, new):
    """IPS patch; the ROM grows, so the area past the original is compared
    against zeros and a final 1-byte record at the last offset sets the size."""
    out = bytearray(b'PATCH')
    o = orig + bytes(len(new) - len(orig))
    i = 0
    while i < len(new):
        if new[i] == o[i]: i += 1; continue
        j = i
        while j < len(new) and j - i < 0xFFFF and new[j] != o[j]:
            j += 1
        start = i
        if start == 0x454F46: start -= 1  # an offset spelling 'EOF' is not allowed
        chunk = new[start:j]
        out += start.to_bytes(3, 'big') + len(chunk).to_bytes(2, 'big') + chunk
        i = j
    last = len(new) - 1
    out += last.to_bytes(3, 'big') + (1).to_bytes(2, 'big') + new[last:last + 1]
    out += b'EOF'
    return bytes(out)

def apply_ips(orig, patch):
    rom = bytearray(orig); i = 5
    assert patch[:5] == b'PATCH'
    while patch[i:i + 3] != b'EOF':
        off = int.from_bytes(patch[i:i + 3], 'big'); n = int.from_bytes(patch[i + 3:i + 5], 'big'); i += 5
        if n == 0:
            n = int.from_bytes(patch[i:i + 2], 'big'); data = patch[i + 2:i + 3] * n; i += 3
        else:
            data = patch[i:i + n]; i += n
        if len(rom) < off + n: rom += bytes(off + n - len(rom))
        rom[off:off + n] = data
    return bytes(rom)

def main(src, trp, outrom, outips):
    orig = open(src, 'rb').read()
    assert len(orig) == 0x40000
    rom = bytearray(orig) + bytearray(0x40000)
    tr = load_tr(trp)

    # segment the original text bank
    segs = []
    i = 0x18000
    while i < 0x19b60:
        j = orig.index(b'#', i)
        segs.append((0xA000 + i - 0x18000, 0xA000 + j - 0x18000))
        i = j + 1
    missing = [f'{a:04x}' for a, _ in segs if a not in tr]
    if missing: print('WARNING untranslated:', ' '.join(missing))
    extra = [f'{a:04x}' for a in tr if a not in dict(segs)]
    if extra: raise SystemExit('unknown addresses: ' + ' '.join(extra))

    # layout: table in bank NEWBANK, strings follow, spill into next banks
    entries = [(a, e) for a, e in segs if a in tr]
    tsize = len(entries) * 7 + 2
    bank, pos = NEWBANK, tsize
    table = bytearray()
    for a, e in entries:
        b = encode(a, tr[a])
        if pos + len(b) > BANKSZ: bank += 1; pos = 0
        off = bank * BANKSZ + pos
        rom[off:off + len(b)] = b
        table += a.to_bytes(2, 'little') + (0xA000 + pos).to_bytes(2, 'little') + bytes([bank]) + e.to_bytes(2, 'little')
        pos += len(b)
    table += b'\0\0'
    rom[NEWBANK * BANKSZ:NEWBANK * BANKSZ + len(table)] = table
    print(f'{len(entries)} strings, text uses banks {NEWBANK:#x}-{bank:#x}, last bank {pos} bytes')

    # code patches in bank 0
    code, chr_addr = asm_hook()
    o = HOOK - 0x4000
    assert all(x == 0 for x in orig[o:o + len(code)]), 'hook area not free'
    assert HOOK + len(code) <= 0x6000
    rom[o:o + len(code)] = code
    assert orig[0x1A06:0x1A09] == bytes([0x32, 0xE9, 0xF3])
    rom[0x1A06:0x1A09] = bytes([0xC3, HOOK & 0xFF, HOOK >> 8])
    assert orig[0x1A48:0x1A4B] == bytes([0xCB, 0xFF, 0x4F])
    rom[0x1A48:0x1A4B] = bytes([0xCD, chr_addr & 0xFF, chr_addr >> 8])
    print(f'hook {len(code)} bytes at {HOOK:#x}, CHR at {chr_addr:#x}')

    # menus
    for n, w in MENU_WORDS.items():
        put_field(rom, MENU11 + 11 * n, 11, w, 10)
    for off, w in MENU16.items():
        put_field(rom, off, 16, w, 14)

    open(outrom, 'wb').write(rom)
    patch = ips(orig, bytes(rom))
    assert apply_ips(orig, patch) == bytes(rom), 'IPS self-check failed'
    open(outips, 'wb').write(patch)
    print('wrote', outrom, outips)

if __name__ == '__main__':
    main(*sys.argv[1:5])
