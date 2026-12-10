# MSX Japanese character set (partial) -> unicode
kata = "。「」、・ヲァィゥェォャュョッーアイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン゛゜"
hira_e0 = "たちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわん"
hira_86 = "をぁぃぅぇぉゃゅょっ　あいうえおかきくけこさしすせそ"
def dec(b):
    if 0x20<=b<0x7f: return chr(b)
    if 0xa1<=b<=0xdf: return kata[b-0xa1]
    if 0xe0<=b<=0xfd: return hira_e0[b-0xe0]
    if 0x86<=b<=0x9f: return hira_86[b-0x86]
    return None
