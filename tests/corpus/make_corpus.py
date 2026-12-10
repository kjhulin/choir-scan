"""Builds the public-domain test scores in tests/data/corpus from the music21 corpus.

Each piece is rendered by Verovio as letter-size pages 2100 px wide (as the app draws a
PDF page), with part names on the first line of music and, for some pieces, short
names after. expected.json holds, per line of music, who sings
on each 5-line staff, from the part each staff belongs to.

  python tests/corpus/make_corpus.py [out_dir]       (then tests/make_words.py on the pages)

Needs music21, verovio and cairosvg. Pieces and their encodings are public domain
(see the music21 corpus license); the renders are new images.
"""
import copy, io, json, os, re, sys

import cairosvg
import music21 as m
import verovio
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "data", "corpus")

# name, corpus path, bars, codes per part (None = keyboard, skipped), short names, options (zoom)
PIECES = [
    # Canto, Alto, Tenor, Quinto (a second tenor here), Basso, Continuo
    ("monteverdi-madrigal-5-1", "monteverdi/madrigal.5.1", (1, 30),
     [["S"], ["A"], ["T1"], ["T2"], ["B"], None], None, {"zoom": 0.6}),
    # Canto, Quinto (a second soprano here), Alto, Tenor, Basso; short names after the first line
    ("monteverdi-madrigal-3-1", "monteverdi/madrigal.3.1", (1, 36),
     [["S1"], ["S2"], ["A"], ["T"], ["B"]], ["C.", "Q.", "A.", "T.", "B."], {"zoom": 0.65}),
    ("palestrina-agnus", "palestrina/Agnus_01", (1, 36),
     [["S"], ["A"], ["T1"], ["T2"], ["B"]], None, {"zoom": 0.6}),
    ("beach-prayer", "beach/prayer_of_a_tired_child", (1, 31),
     [["S1"], ["S2"], ["A1"], ["A2"], None, None], ["S. I", "S. II", "A. I", "A. II", "Pno.", ""], {"zoom": 0.6}),
    ("bach-bwv66-6", "bach/bwv66.6", (0, 10),
     [["S"], ["A"], ["T"], ["B"]], None, {"zoom": 0.8}),
]


def staves_per_system(svg: str) -> list[list[int]]:
    out = []
    for chunk in svg.split('class="system"')[1:]:
        seen: list[int] = []
        for n in re.findall(r'class="staff" data-n="(\d+)"', chunk):
            if int(n) not in seen:
                seen.append(int(n))
        out.append(sorted(seen))
    return out


def build(name, path, bars, codes, short, opts):
    s = m.corpus.parse(path)
    ex = s.measures(*bars)
    if short:
        for p, ab in zip(ex.parts, short):
            p.partAbbreviation = ab
    folder = os.path.join(OUT, name)
    os.makedirs(folder, exist_ok=True)
    xml = os.path.join(folder, "score.musicxml")
    ex.write("musicxml", xml)
    tk = verovio.toolkit()
    # The page is drawn 2100 px wide; [zoom] < 1 puts more music on it (smaller staves)
    width = round(2100 / opts.get("zoom", 1.0))
    tk.setOptions({"pageWidth": width, "pageHeight": round(width * 11 / 8.5), "scale": 100, "footer": "none",
                   "header": "auto", "svgAdditionalAttribute": ["staff@n"], "condense": "none"})
    tk.loadFile(xml)
    # Verovio's staff numbers follow the score's staves: a part with two staves (piano) has two
    staff_codes: list = []
    for p, c in zip(ex.parts, codes):
        staff_codes.append(c)
    pages, labels = [], []
    for i in range(1, tk.getPageCount() + 1):
        svg = tk.renderToSVG(i)
        png = cairosvg.svg2png(bytestring=svg.encode(), output_width=2100, background_color="white")
        im = Image.open(io.BytesIO(png)).convert("L")
        fname = f"page-{i}.png"
        im.save(os.path.join(folder, fname), optimize=True)
        pages.append(fname)
        for staves in staves_per_system(svg):
            labels.append([list(staff_codes[n - 1]) if staff_codes[n - 1] is not None else [] for n in staves])
    os.remove(xml)
    json.dump({"source": f"music21 corpus: {path}, bars {bars[0]}-{bars[1]}", "pages": pages, "labels": labels},
              open(os.path.join(folder, "expected.json"), "w"), indent=1)
    print(name, len(pages), "pages", len(labels), "systems", [len(r) for r in labels])


if __name__ == "__main__":
    for piece in PIECES:
        build(*piece)
