"""Small checks of lyric line numbering and syllables, no models needed."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import compat  # noqa: F401,E402
from choirscan.lyrics import Word, _numbered_lines, _syllables, _monotonic  # noqa: E402

def line(y, texts, x0=100):
    out, x = [], x0
    for t in texts:
        out.append(Word(t, x, y, x + 10 * len(t), y + 20)); x += 10 * len(t) + 30
    return out

# Verse numbers printed as "1.The" and "2. They"; a stray one-word line in between
words = line(100, ["1.The", "first", "No-", "well"]) + line(118, ["p"]) + line(140, ["2.", "They", "look-", "ed", "up"]) \
      + line(180, ["And", "by", "the", "light"])
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(words)]
assert [n for n, _ in got] == [[1], [2], [3]], got
assert got[0][1][0] == "1.The" and got[1][1][0] == "They", got
syl = _syllables(_numbered_lines(words)[0][1])
assert [(s.text, s.syllabic) for s in syl] == [("The", "single"), ("first", "single"), ("No", "begin"), ("well", "end")], syl
assert _monotonic([1, 3, 2, 4]) == [1, 2.5, 2.5, 4]
# A line marked for two verses ("1,2. have mer-cy"), and "1," read for "1." off a photo
both = line(100, ["1,2.", "have", "mer-", "cy", "on", "us;"])
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(both)]
assert got == [([1, 2], ["have", "mer-", "cy", "on", "us;"])], got
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(line(100, ["1,", "2.", "have", "mer-", "cy"]))]
assert got == [([1, 2], ["have", "mer-", "cy"])], got
photo = line(100, ["1,", "As", "I", "kneel"]) + line(140, ["2,", "All", "I", "have"])
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(photo)]
assert got == [([1], ["As", "I", "kneel"]), ([2], ["All", "I", "have"])], got
print("PASS: lyric units")

# --- Refrains printed once beside stacked verses are sung in every verse ---
# "The First Nowell": three verses, then the refrain on the level of verse 2
verses = line(100, ["1.The", "first", "No-", "well", "the", "an-", "gels"]) \
       + line(140, ["2.They", "look-", "ed", "up", "and", "saw", "a"]) \
       + line(180, ["3.And", "by", "the", "light", "of", "that", "same"])
refrain = line(140, ["Born", "is", "the", "King", "of", "Is-", "ra-", "el."], x0=900)
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(verses + refrain)]
assert ([1, 2, 3], ["Born", "is", "the", "King", "of", "Is-", "ra-", "el."]) in got, got
assert ([2], ["2.They", "look-", "ed", "up", "and", "saw", "a"]) in got, got
assert sorted(n[0] for n, _ in got if len(n) == 1) == [1, 2, 3], got
# The refrain on a line of its own between verse lines must not take a verse number either
refrain = line(120, ["Born", "is", "the", "King"], x0=900)
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(verses + refrain)]
assert ([1, 2, 3], ["Born", "is", "the", "King"]) in got and len(got) == 4, got
assert dict((tuple(n), l) for n, l in got)[(3,)][0] == "3.And", got
# Unnumbered verses with the refrain level with verse 1
plain = line(100, ["Glo-", "ry", "to", "God"]) + line(140, ["Peace", "on", "the", "earth"]) + line(100, ["A-", "men"], x0=600)
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(plain)]
assert got == [([1], ["Glo-", "ry", "to", "God"]), ([2], ["Peace", "on", "the", "earth"]), ([1, 2], ["A-", "men"])], got
# One verse that runs on to a second line further right is still one verse, not a refrain
run_on = line(100, ["Hast", "du", "denn"]) + line(140, ["Je", "su"], x0=600)
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(run_on)]
assert got == [([1], ["Hast", "du", "denn", "Je", "su"])], got
# ... also when it steps down part way along (an engraver's dodge around a low note)
step = line(100, ["-", "nom", "-", "men;"]) + line(135, ["Die", "Für-", "sten", "stehn"], x0=500)
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(step)]
assert got == [([1], ["-", "nom", "-", "men;", "Die", "Für-", "sten", "stehn"])], got
# ... and a word carried over from the line before, a little higher ("- ste;" / "Er hilft aus")
step = line(95, ["ste;"]) + line(120, ["Er", "hilft", "aus", "Noth"], x0=300)
got = [(n, [w.text for w in l]) for n, l in _numbered_lines(step)]
assert got == [([1], ["ste;", "Er", "hilft", "aus", "Noth"])], got

# --- Hyphens the OCR left out are found on the image ---
import cv2, numpy as np  # noqa: E401,E402
from choirscan.lyrics import _restore_hyphens  # noqa: E402

def draw(items, extra=None):
    """White image with words at x positions; returns the image and the OCR boxes (words only)."""
    img = np.full((120, 900), 255, np.uint8)
    boxes = []
    for text, x, is_word in items:
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 1.2, 2)
        cv2.putText(img, text, (x, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2)
        if is_word:
            boxes.append(Word(text, x, 70 - th, x + tw, 70 + base))
    if extra:
        extra(img)
    return img, boxes

img, ws = draw([("Her", 40, True), ("-", 160, False), ("ren", 240, True), ("and", 400, True), ("No", 560, True), ("well", 700, True)])
got = [(s.text, s.syllabic) for s in _syllables(_restore_hyphens(ws, img))]
assert got == [("Her", "begin"), ("ren", "end"), ("and", "single"), ("No", "single"), ("well", "single")], got
# An extender line on the baseline is a melisma, not a hyphen
img, ws = draw([("Lord", 40, True), ("glo", 400, True)], lambda im: cv2.line(im, (160, 70), (360, 70), 0, 2))
assert [s.syllabic for s in _syllables(_restore_hyphens(ws, img))] == ["single", "single"]
# A hyphen after the last word of a line: the word goes on in the next system
img, ws = draw([("ver", 40, True), ("-", 140, False)])
assert [s.syllabic for s in _syllables(_restore_hyphens(ws, img))] == ["begin"]
# Without an image nothing changes
assert _restore_hyphens(ws, None) == ws
# On a real engraving: "Her - ren;" in BWV 10.7, where the OCR missed the hyphen
import json  # noqa: E402
data = os.path.join(HERE, "data", "img")
for name in ("bwv10.7_closed_p1.png", "bwv10.7_closed_photo.jpg"):
    g = cv2.imread(os.path.join(data, name), cv2.IMREAD_GRAYSCALE)
    boxes = [Word(w["text"], w["left"], w["top"], w["right"], w["bottom"])
             for w in json.load(open(os.path.join(data, name.rsplit(".", 1)[0] + ".words.json")))]
    her = next(i for i, w in enumerate(boxes) if w.text == "Her")
    pair = [boxes[her]] + [w for w in boxes[her + 1:her + 3] if w.text != "-"][:1]  # drop it if the OCR did see it
    assert pair[1].text.startswith("ren"), pair
    assert [s.syllabic for s in _syllables(_restore_hyphens(pair, g))] == ["begin", "end"], name
    # and none between two separate words: "freut sich"
    k = next(i for i, w in enumerate(boxes) if w.text == "freut")
    assert [s.syllabic for s in _syllables(_restore_hyphens(boxes[k:k + 2], g))] == ["single", "single"], name
print("PASS: refrains and hyphens")

# --- Only text in the band under a staff is sung: not footers, footnotes or chords ---
from choirscan.lyrics import _in_lyric_band  # noqa: E402
from choirscan.pipeline import StaffBox  # noqa: E402

staff = StaffBox(system=0, top=0, bottom=60, left=0, right=1600, staves=1, layout_index=0, slot=0)
texts = lambda ws: [w.text for w in ws]  # noqa: E731
verse1 = line(75, ["Lit-", "tle", "lamb,", "who", "made", "thee?"])
verse2 = line(100, ["Dost", "thou", "know", "who", "made", "thee?"])
# A copyright block right under the last staff of the page, and a purchase stamp
footer = line(150, ["©", "Copyright", "1982", "Some", "Music", "Limited."], x0=500) \
       + line(172, ["Arranged", "by", "Some", "One"], x0=550) \
       + line(194, ["All", "Rights", "Reserved."], x0=560)
got = texts(_in_lyric_band(staff, verse1 + verse2 + footer))
assert got == texts(verse1 + verse2), got
stamp = line(128, ["Supplier:", "Somewhere.com", "for", "someone.", "Order", "2633802."], x0=200)
assert texts(_in_lyric_band(staff, verse1 + verse2 + stamp)) == texts(verse1 + verse2)
# Even a footer that doesn't say "copyright" is dropped once it is well clear of the lyrics
plain_footer = line(160, ["Joyful", "Songs", "for", "Winter"], x0=600)
assert texts(_in_lyric_band(staff, verse1 + plain_footer)) == texts(verse1)
# A footnote under a staff with no lyrics, and its mark in the music
note = line(90, ["*", "Piano:", "glissando", "on", "white", "notes."])
assert _in_lyric_band(staff, note) == []
assert texts(_in_lyric_band(staff, line(90, ["*Accompaniment", "to", "be", "played"]))) == []
# Guitar chords for the staff below are not words
chords = line(120, ["Gm", "Cm6", "D7", "Gm", "A°"])
assert texts(_in_lyric_band(staff, verse1 + chords)) == texts(verse1)
# A line starting with "A" is not a line of chords, and "a" is sung, except in "a tempo"
assert texts(_in_lyric_band(staff, line(75, ["A", "Babe", "is", "born"]))) == ["A", "Babe", "is", "born"]
assert texts(_in_lyric_band(staff, line(75, ["such", "a", "ten-", "der", "a", "tempo"]))) == ["such", "a", "ten-", "der"]
# dynamics drop out word by word
assert texts(_in_lyric_band(staff, line(75, ["pp", "Ky-", "ri-", "e"]))) == ["Ky-", "ri-", "e"]
# Four stacked verses reach well below one staff height and all count
stack = [w for k in range(4) for w in line(75 + 25 * k, [f"{k + 1}.Verse", "words", "go", "here"])]
assert len(_in_lyric_band(staff, stack)) == 16
# Lyrics between the two staves of a grand staff stay
grand = StaffBox(system=0, top=0, bottom=156, left=0, right=1600, staves=2, layout_index=0, slot=0)
assert texts(_in_lyric_band(grand, line(70, ["Ky-", "ri-", "e"]))) == ["Ky-", "ri-", "e"]
print("PASS: lyric band")
