"""Makes the keyboard test images from bars 1-8 of Bach's BWV 66.6 (public domain).

    melody_piano.png  a melody staff over a piano grand staff (right hand soprano + alto,
                      left hand tenor + bass, two voices per staff)
    organ.png         organ: manuals (right hand soprano + alto, left hand tenor) and a
                      pedal staff (bass)

    cd tests/data/keyboard && python make_keyboard.py
"""
import copy, io, music21 as m, verovio, cairosvg
from PIL import Image
import numpy as np

s = m.corpus.parse('bach/bwv66.6')
ex = s.measures(1, 8)
for p in ex.parts:
    for n in p.recurse().notes:
        n.lyrics = []
S, A, T, B = ex.parts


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


def staff(upper, lower, clef, name):
    """Two voices of the chorale on one staff, upper stems up."""
    out = m.stream.PartStaff()
    out.partName = name
    for i, (mu, ml) in enumerate(zip(upper.getElementsByClass('Measure'), lower.getElementsByClass('Measure'))):
        nm = m.stream.Measure(number=mu.number)
        if i == 0:
            nm.insert(0, copy.deepcopy(clef))
            nm.insert(0, copy.deepcopy(upper.recurse().getElementsByClass(m.key.KeySignature).first()))
            nm.insert(0, copy.deepcopy(upper.recurse().getElementsByClass(m.meter.TimeSignature).first()))
        for k, src in enumerate((mu, ml)):
            v = m.stream.Voice(id=str(k + 1))
            for n in src.notesAndRests:
                c = copy.deepcopy(n)
                if not c.isRest:
                    c.stemDirection = 'up' if k == 0 else 'down'
                v.insert(n.offset, c)
            nm.insert(0, v)
        out.append(nm)
    return out


def single(part, clef, name):
    out = m.stream.PartStaff()
    out.partName = name
    for i, mm in enumerate(part.getElementsByClass('Measure')):
        nm = copy.deepcopy(mm)
        for c in nm.getElementsByClass((m.clef.Clef, m.key.KeySignature, m.meter.TimeSignature)):
            nm.remove(c)
        if i == 0:
            nm.insert(0, copy.deepcopy(clef))
            nm.insert(0, copy.deepcopy(part.recurse().getElementsByClass(m.key.KeySignature).first()))
            nm.insert(0, copy.deepcopy(part.recurse().getElementsByClass(m.meter.TimeSignature).first()))
        out.append(nm)
    return out


# Melody + piano
score = m.stream.Score()
melody = copy.deepcopy(S); melody.partName = ''
rh = staff(S, A, m.clef.TrebleClef(), '')
lh = staff(T, B, m.clef.BassClef(), '')
score.insert(0, melody); score.insert(0, rh); score.insert(0, lh)
score.insert(0, m.layout.StaffGroup([rh, lh], symbol='brace'))
render(score, '/tmp/melody_piano').save('melody_piano.png')

# Organ: manuals with a brace, pedals below
score = m.stream.Score()
rh = staff(S, A, m.clef.TrebleClef(), '')
lh = single(T, m.clef.BassClef(), '')
ped = single(B, m.clef.BassClef(), '')
score.insert(0, rh); score.insert(0, lh); score.insert(0, ped)
score.insert(0, m.layout.StaffGroup([rh, lh], symbol='brace'))
render(score, '/tmp/organ').save('organ.png')
