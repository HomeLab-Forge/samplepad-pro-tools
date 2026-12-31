"""The 5x7 font of the play view, the training screens and the start-up screen's last line, and the width of a text in it."""
# 0x20..0x5F, five columns per character, bit 0 = top row
FONT = bytes.fromhex(
    '0000000000' '00005f0000' '0007000700' '147f147f14' '242a7f2a12' '2313086462' '3649562050' '0008070300'
    '001c224100' '0041221c00' '2a1c7f1c2a' '08083e0808' '0080703000' '0808080808' '0000606000' '2010080402'
    '3e5149453e' '00427f4000' '7249494946' '2141494d33' '1814127f10' '2745454539' '3c4a494931' '4121110907'
    '3649494936' '464949291e' '0000140000' '0040340000' '0008142241' '1414141414' '0041221408' '0201590906'
    '3e415d594e' '7c1211127c' '7f49494936' '3e41414122' '7f4141413e' '7f49494941' '7f09090901' '3e41415173'
    '7f0808087f' '00417f4100' '2040413f01' '7f08142241' '7f40404040' '7f021c027f' '7f0408107f' '3e4141413e'
    '7f09090906' '3e4151215e' '7f09192946' '2649494932' '03017f0103' '3f4040403f' '1f2040201f' '3f4038403f'
    '6314081463' '0304780403' '61594d4543' '007f414141' '0204081020' '004141417f' '0402010204' '4040404040')
# 0x60..0x7F; g j p q y use row 7 as a descender
FONT += bytes.fromhex(
    '0001020400' '2054545478' '7f48444438' '3844444420' '384444487f' '3854545418' '087e090102' '18a4a4a47c'
    '7f08040478' '00447d4000' '4080847d00' '7f10284400' '00417f4000' '7c04180478' '7c08040478' '3844444438'
    'fc24242418' '18242424fc' '7c08040408' '4854545420' '043f444020' '3c4040207c' '1c2040201c' '3c4030403c'
    '4428102844' '1ca0a0a07c' '4464544c44' '0008364100' '00007f0000' '0041360800' '1008081008' '0000000000')
FONT += bytes.fromhex('081c3e7f00' '7f3e1c0800')   # 0x80 a left arrow, 0x81 a right arrow
assert len(FONT) == 98 * 5

def text_width(t):
    """Width ptext gives t: blank columns around each glyph dropped, 1 px between glyphs, 3 px per space."""
    x = last = 0
    for ch in t.encode('latin-1'):
        if ch == 0x20:
            x += 3
            continue
        on = False
        for b in FONT[(ch - 0x20) * 5:(ch - 0x20) * 5 + 5]:
            if b:
                on = True
                x += 1
                last = x
            elif on:
                x += 1
        x = last + 1
    return last

LFW = max(text_width('A.....'), text_width('B.....'))   # a load field's fixed width: the layer letter and five dots
