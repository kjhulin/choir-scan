"""Desktop stand-in for ML Kit text recognition: writes word boxes (like ML Kit 'elements') as JSON."""
import sys, json
from rapidocr import RapidOCR
ocr = RapidOCR()
for img in sys.argv[1:]:
    res = ocr(img, return_word_box=True)
    words = []
    wr = getattr(res, 'word_results', None)
    if not getattr(res, 'txts', None):
        pass  # a page with no text
    elif wr:
        for line in wr:
            for item in line:
                text, score, box = item[0], item[1], item[2]
                xs=[p[0] for p in box]; ys=[p[1] for p in box]
                words.append(dict(text=text, left=min(xs), top=min(ys), right=max(xs), bottom=max(ys)))
    else:
        for box, text in zip(res.boxes if res.boxes is not None else [], res.txts):
            xs=[p[0] for p in box]; ys=[p[1] for p in box]
            toks=text.split(); n=max(sum(len(t) for t in toks),1); x=min(xs); w=max(xs)-min(xs)
            for t in toks:
                ww=w*len(t)/n; words.append(dict(text=t,left=x,top=min(ys),right=x+ww,bottom=max(ys))); x+=ww
    out = img.rsplit('.',1)[0] + '.words.json'
    json.dump(words, open(out,'w'))
    print(out, len(words), ' '.join(w['text'] for w in words)[:150])
