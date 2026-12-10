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
first = m.stream.Score()
for p in ex.parts:
    first.insert(0, p.measures(1, 4))
second = m.stream.Score()
solo = copy.deepcopy(ex.parts[0].measures(5, 8)); solo.partName = 'Solo'
for n in solo.recurse().notes:
    n.transpose(-5, inPlace=True)
second.insert(0, solo)
for p in ex.parts:
    second.insert(0, p.measures(5, 8))
a = render(first, '/tmp/sys1'); b = render(second, '/tmp/sys2')
out = Image.new('L', (2100, a.height + b.height + 60), 255)
out.paste(a, (0, 0)); out.paste(b, (0, a.height + 60))
out.save('solo_in_system2.png')
