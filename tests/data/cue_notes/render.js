// Engraves a MusicXML file with the app's Verovio and saves a PNG plus word boxes (an OCR stand-in).
// node tests/data/cue_notes/render.js in.musicxml out.png   (needs playwright with Chromium)
const fs = require('fs');
const verovio = require(require('path').join(__dirname, '../../../app/src/main/assets/score/verovio-toolkit-wasm.js'));
const { chromium } = require('playwright');
(async () => {
  const [inp, outPng] = process.argv.slice(2);
  await new Promise((r) => verovio.module.onRuntimeInitialized = r);
  const tk = new verovio.toolkit();
  tk.setOptions({ pageWidth: 1400, pageHeight: 2970, scale: 150, adjustPageHeight: true, breaks: 'encoded', footer: 'none', header: 'none', lyricSize: 4.0 });
  tk.loadData(fs.readFileSync(inp, 'utf8'));
  const svg = tk.renderToSVG(1);
  const browser = await chromium.launch();
  const page = await browser.newPage({ deviceScaleFactor: 1 });
  await page.setContent(`<html><body style="margin:0;background:white">${svg}</body></html>`);
  const el = await page.$('svg');
  const box = await el.boundingBox();
  await page.setViewportSize({ width: Math.ceil(box.width), height: Math.ceil(box.height) });
  const words = await page.evaluate(() => {
    const out = [];
    for (const t of Array.from(document.querySelectorAll('text')).filter((t)=>!t.parentElement.closest('text') && !/^(Melody|\d+)$/.test(t.textContent.trim()) && !t.closest('g.mNum'))) {
      const r = t.getBoundingClientRect(); const s = t.textContent.trim();
      if (!s) continue;
      const toks = s.split(/\s+/); const n = toks.reduce((a, b) => a + b.length, 0) + toks.length - 1;
      let x = r.left; const w = r.width;
      for (const k of toks) { const ww = w * k.length / n; out.push({ text: k, left: x, top: r.top, right: x + ww, bottom: r.bottom }); x += ww + w / n; }
    }
    return out;
  });
  await page.screenshot({ path: outPng, fullPage: true });
  fs.writeFileSync(outPng.replace(/\.png$/, '.words.json'), JSON.stringify(words));
  console.log(words.map((w) => w.text).join(' '));
  await browser.close();
})();
