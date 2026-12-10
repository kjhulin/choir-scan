# Clean score view

`score.html` engraves the section's `practice.musicxml` with Verovio inside a WebView
(see `ui/ScoreView.kt`) and highlights the notes that are sounding.

`verovio-toolkit-wasm.js` is Verovio 6.4.1, unmodified, from the npm package `verovio`
(`dist/verovio-toolkit-wasm.js`). Verovio is © RISM Digital Center and contributors,
LGPL-3.0 (https://github.com/rism-digital/verovio). It embeds the Leipzig and Bravura
music fonts (SIL Open Font License 1.1). To replace it, drop another build of the same
file here; nothing else depends on its internals beyond the public toolkit API.

Update:

    npm pack verovio@<version> && tar xzf verovio-<version>.tgz
    cp package/dist/verovio-toolkit-wasm.js app/src/main/assets/score/

`layout.js` reshapes the practice MusicXML for the player's "Music layout" settings
(`ui/MusicLayout.kt`) before Verovio engraves it: two sung parts per staff (SA / TB),
your part bigger or alone, one verse, lyrics only under your part. The audio never uses it.

Text is drawn with Verovio's embedded Liberation Serif (`fontTextLiberation`, SIL OFL 1.1),
the font Verovio measures lyrics with; phones have no Times, and their stand-in serif is wider,
which made words crowd into each other.
