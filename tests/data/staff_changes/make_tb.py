import copy, io, music21 as m, verovio, cairosvg
from PIL import Image
import numpy as np
s = m.corpus.parse('bach/bwv66.6')
ex = s.measures(1, 8)
for p in ex.parts:
    for n in p.recurse().notes:
        n.lyrics = []
def render(score, path):
    score.write('musicxml', path + '.musicxml')
    tk = verovio.toolkit()
    tk.setOptions({'pageWidth': 2400, 'pageHeight': 3000, 'adjustPageHeight': True, 'scale': 40, 'breaks': 'none',
                   'footer': 'none', 'header': 'none'})
    tk.loadFile(path + '.musicxml')
    png = cairosvg.svg2png(bytestring=tk.renderToSVG(1).encode(), output_width=2100, background_color='white')
    im = Image.open(io.BytesIO(png)).convert('L')
    a = np.array(im); rows = np.where(a.min(axis=1) < 200)[0]
    return im.crop((0, max(rows[0] - 20, 0), im.width, rows[-1] + 40))
def merged(t, b):
    pa = m.stream.Part(); pa.partName = 'Men'
    for i, (ma, mb) in enumerate(zip(t.getElementsByClass('Measure'), b.getElementsByClass('Measure'))):
        nm = m.stream.Measure(number=ma.number)
        for el in ma.getElementsByClass((m.meter.TimeSignature, m.key.KeySignature)): nm.insert(el.offset, copy.deepcopy(el))
        if i == 0:
            nm.insert(0, m.clef.BassClef()); nm.insert(0, m.key.KeySignature(3)); nm.insert(0, m.meter.TimeSignature('4/4'))
        for k, src in enumerate((ma, mb)):
            v = m.stream.Voice(id=str(k + 1))
            for n in src.notesAndRests:
                n2 = copy.deepcopy(n); n2.stemDirection = 'up' if k == 0 else 'down'; v.insert(n.offset, n2)
            nm.insert(0, v)
        pa.append(nm)
    return pa
S, A, T, B = ex.parts
first = m.stream.Score()
for p in (S.measures(1, 4), A.measures(1, 4)): first.insert(0, p)
first.insert(0, merged(T.measures(1, 4), B.measures(1, 4)))
second = m.stream.Score()
t2 = copy.deepcopy(T.measures(5, 8))
t2.getElementsByClass('Measure')[0].insert(0, m.clef.TenorClef())
for c in list(t2.recurse().getElementsByClass(m.clef.BassClef)): c.activeSite.remove(c)
for p in (S.measures(5, 8), A.measures(5, 8), t2, B.measures(5, 8)): second.insert(0, p)
a = render(first, '/tmp/tb1'); b = render(second, '/tmp/tb2')
out = Image.new('L', (2100, a.height + b.height + 60), 255)
out.paste(a, (0, 0)); out.paste(b, (0, a.height + 60))
out.save('tb_shared_then_split.png')
