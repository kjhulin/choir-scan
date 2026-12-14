"use strict";
// Reshapes the practice MusicXML (one part per voice) before Verovio engraves it, for the player's layout
// settings. Nothing here changes what is played: the audio always comes from the untouched practice file.
//
//   staves: "all"     every part on its own staff (the practice file as is)
//           "pairs"   two sung parts share a staff, stems up / stems down (SA and TB in SATB music)
//           "bigmine" every part, other parts' staves drawn smaller
//           "mine"    only your part
//   lyrics: "all"     lyrics under every staff that has them
//           "mine"    only under your staff (or the top staff with lyrics when no part is yours)
//   verse:  0 = every verse, n = only verse n (MusicXML lyric number)
//
// Returns { xml, staves } where staves[n - 1] says which original parts staff n shows:
//   [{ part, voices: [lo, hi] }]: notes in Verovio layer (MusicXML voice) lo..hi belong to that part.
const ScoreLayout = (() => {
  const KEYBOARD = /^(Pno|Org|Ped)/;

  function kids(el, tag) { return Array.from(el.children).filter((c) => !tag || c.tagName === tag); }
  function kid(el, tag) { return kids(el, tag)[0] || null; }
  function text(el, tag) { const c = el && kid(el, tag); return c ? c.textContent.trim() : ""; }
  function gcd(a, b) { while (b) [a, b] = [b, a % b]; return a; }
  function lcm(a, b) { return a / gcd(a, b) * b; }

  function partInfo(doc, part, k) {
    const sp = Array.from(doc.querySelectorAll("part-list > score-part")).find((s) => s.getAttribute("id") === part.getAttribute("id"));
    const name = sp ? text(sp, "part-name") : "";
    const code = sp ? text(sp, "part-abbreviation") : "";
    let clef = null, staves = 1;
    const divs = new Set();
    for (const m of kids(part, "measure")) for (const a of kids(m, "attributes")) {
      const c = kid(a, "clef");
      if (c && !clef) clef = { sign: text(c, "sign"), line: parseInt(text(c, "line") || "0", 10), oct: parseInt(text(c, "clef-octave-change") || "0", 10) };
      const s = kid(a, "staves");
      if (s) staves = Math.max(staves, parseInt(s.textContent, 10) || 1);
      const d = kid(a, "divisions");
      if (d) divs.add(parseInt(d.textContent, 10) || 1);
    }
    let family = null;
    if (clef) {
      if (clef.sign === "G") family = clef.oct < 0 ? "low" : "high";
      else if (clef.sign === "F") family = "low";
      else if (clef.sign === "C") family = clef.line <= 3 ? "high" : "low";
    }
    const sung = !KEYBOARD.test(code) && !/piano|organ|keyboard|accomp|harp|guitar/i.test(name);
    const lyrics = part.getElementsByTagName("lyric").length > 0;
    return { k, el: part, sp, name, code, family, sung, combinable: sung && staves === 1 && !!family, divs, lyrics };
  }

  /** Greedy pairs of neighbouring sung parts in the same clef family: SATB -> SA TB, SSAATTBB -> SS AA TT BB. */
  function groups(info) {
    const out = [];
    for (let k = 0; k < info.length; k++) {
      const a = info[k], b = info[k + 1];
      if (b && a.combinable && b.combinable && a.family === b.family) { out.push([a, b]); k++; }
      else out.push([a]);
    }
    return out;
  }

  function dropLyrics(part) {
    Array.from(part.getElementsByTagName("lyric")).forEach((l) => l.remove());
  }

  // Which part keeps its lyrics on a shared staff: yours if it is on it, else the upper one (if it has any)
  function lyricOwner(group, mine) {
    const m = group.find((p) => p.k === mine);
    if (m && m.lyrics) return m;
    return group.find((p) => p.lyrics) || group[0];
  }

  function setStem(note, dir) {
    if (note.getElementsByTagName("rest").length) return;
    let s = kid(note, "stem");
    if (!s) {
      s = note.ownerDocument.createElement("stem");
      // stem goes after type/dot/accidental/time-modification; Verovio doesn't mind the exact place
      const before = kid(note, "notehead") || kid(note, "staff") || kid(note, "beam") || kid(note, "notations") || kid(note, "lyric");
      note.insertBefore(s, before);
    }
    s.textContent = dir;
  }

  function setVoice(note, v) {
    let el = kid(note, "voice");
    if (!el) {
      el = note.ownerDocument.createElement("voice");
      const before = kid(note, "type") || kid(note, "dot") || kid(note, "stem") || kid(note, "notations") || kid(note, "lyric");
      note.insertBefore(el, before);
    }
    el.textContent = String(v);
  }

  /**
   * Copies one part's measure content into [into], with durations rescaled to [L] divisions, voices shifted
   * by [voiceBase], stems set to [stem], and slur/tuplet numbers shifted so the two parts' don't pair up.
   * Returns the duration cursor at the end (in L divisions) and the divisions now in force.
   */
  function copyMeasure(m, into, st) {
    let cursor = 0;
    for (const c of kids(m)) {
      const tag = c.tagName;
      if (tag === "attributes") {
        const d = kid(c, "divisions");
        if (d) { st.div = parseInt(d.textContent, 10) || st.div; d.textContent = String(st.L); }
        kids(c, "clef").forEach((x) => x.remove());
        if (!st.first) {
          // the upper part's key/time/divisions describe the staff; the lower part only adds notes
          Array.from(c.children).forEach((x) => x.remove());
        }
        if (c.children.length) into.appendChild(c);
        continue;
      }
      if (!st.first && tag !== "note" && tag !== "backup" && tag !== "forward") continue;
      const dur = kid(c, "duration");
      let d = 0;
      if (dur) {
        d = Math.round(parseFloat(dur.textContent) * st.L / st.div);
        dur.textContent = String(d);
      }
      if (tag === "note") {
        const v = parseInt(text(c, "voice") || "1", 10);
        setVoice(c, Math.min(4, Math.max(1, v)) + st.voiceBase);
        setStem(c, st.stem);
        for (const el of Array.from(c.getElementsByTagName("slur")).concat(Array.from(c.getElementsByTagName("tuplet")))) {
          const n = parseInt(el.getAttribute("number") || "1", 10);
          if (!st.first) el.setAttribute("number", String(Math.min(16, n + 8)));
        }
        if (!kid(c, "chord") && !kid(c, "grace")) cursor += d;
      } else if (tag === "backup") cursor -= d;
      else if (tag === "forward") {
        cursor += d;
        // a forward inside a second voice (small cue notes for one verse) moves with its voice
        if (kid(c, "voice")) kid(c, "voice").textContent = String(Math.min(4, Math.max(1, parseInt(text(c, "voice"), 10) || 1)) + st.voiceBase);
      }
      into.appendChild(c);
    }
    return cursor;
  }

  function mergePair(doc, a, b) {
    const L = Array.from(new Set([...a.divs, ...b.divs])).reduce(lcm, 1);
    const sa = { first: true, L, div: 1, voiceBase: 0, stem: "up" };
    const sb = { first: false, L, div: 1, voiceBase: 4, stem: "down" };
    const ma = kids(a.el, "measure"), mb = kids(b.el, "measure");
    const clef = a.family === "low"
      ? "<clef><sign>F</sign><line>4</line></clef>" : "<clef><sign>G</sign><line>2</line></clef>";
    ma.forEach((m, i) => {
      const children = kids(m);
      children.forEach((c) => c.remove());
      // copyMeasure moves nodes into m in order; parse attributes first so the shared clef sits up front
      const end = copyMeasure({ children }, m, sa);
      if (i === 0) {
        let at = kid(m, "attributes");
        if (!at) { at = doc.createElement("attributes"); m.insertBefore(at, m.firstChild); }
        const frag = new DOMParser().parseFromString(clef, "application/xml").documentElement;
        at.appendChild(doc.importNode(frag, true));
      }
      const other = mb[i];
      if (!other) return;
      if (end > 0) {
        const back = doc.createElement("backup");
        const d = doc.createElement("duration");
        d.textContent = String(end);
        back.appendChild(d);
        m.appendChild(back);
      }
      copyMeasure({ children: kids(other) }, m, sb);
    });
    // name the shared staff after both parts
    const na = a.name || a.code, nb = b.name || b.code;
    if (a.sp) {
      const pn = kid(a.sp, "part-name"); if (pn) pn.textContent = na + " / " + nb;
      const ab = kid(a.sp, "part-abbreviation"); if (ab) ab.textContent = (a.code || na[0] || "") + "/" + (b.code || nb[0] || "");
    }
    b.el.remove();
    if (b.sp) b.sp.remove();
  }

  function shrink(doc, part, size) {
    const m = kid(part, "measure");
    if (!m) return;
    let at = kid(m, "attributes");
    if (!at) { at = doc.createElement("attributes"); m.insertBefore(at, m.firstChild); }
    const sd = doc.createElement("staff-details");
    const sz = doc.createElement("staff-size");
    sz.textContent = String(size);
    sd.appendChild(sz);
    at.appendChild(sd);
  }

  // Brackets the choir and braces each keyboard instrument, so the staves of a system read as one
  function addGroups(doc, info) {
    const list = doc.querySelector("part-list");
    if (!list) return;
    let n = 1;
    function group(first, last, symbol) {
      if (!first || !last) return;
      const num = n++;
      const start = new DOMParser().parseFromString(
        `<part-group type="start" number="${num}"><group-symbol>${symbol}</group-symbol><group-barline>${symbol === "brace" ? "yes" : "no"}</group-barline></part-group>`,
        "application/xml").documentElement;
      const stop = new DOMParser().parseFromString(`<part-group type="stop" number="${num}"/>`, "application/xml").documentElement;
      list.insertBefore(doc.importNode(start, true), first);
      list.insertBefore(doc.importNode(stop, true), last.nextSibling);
    }
    if (doc.querySelector("part-list > part-group")) return; // the file already has its own groups
    const sung = info.filter((p) => p.sung && p.sp && p.sp.parentNode);
    if (sung.length > 1) group(sung[0].sp, sung[sung.length - 1].sp, "bracket");
    // keyboard hands: neighbouring parts of the same instrument (PnoR + PnoL, OrgR + OrgL + Ped)
    const kb = info.filter((p) => !p.sung && p.sp && p.sp.parentNode);
    let k = 0;
    while (k < kb.length) {
      const inst = kb[k].code.slice(0, 3);
      let j = k;
      while (j + 1 < kb.length && kb[j + 1].k === kb[j].k + 1 && (kb[j + 1].code.slice(0, 3) === inst || kb[j + 1].code === "Ped")) j++;
      if (j > k) group(kb[k].sp, kb[j].sp, "brace");
      k = j + 1;
    }
  }

  function apply(xml, opts, mine) {
    const doc = new DOMParser().parseFromString(xml, "application/xml");
    if (doc.getElementsByTagName("parsererror").length) return null;
    const parts = Array.from(doc.querySelectorAll("score-partwise > part"));
    const info = parts.map((p, k) => partInfo(doc, p, k));
    const has = mine >= 0 && mine < info.length;
    let staves = info.map((p) => [{ part: p.k, voices: [0, 99] }]);

    // One verse only
    const verse = parseInt(opts.verse || 0, 10);
    if (verse > 0) {
      Array.from(doc.getElementsByTagName("lyric")).forEach((l) => {
        if (parseInt(l.getAttribute("number") || "1", 10) !== verse) l.remove();
      });
      info.forEach((p) => { p.lyrics = p.el.getElementsByTagName("lyric").length > 0; });
    }

    // Lyrics only under your staff
    if (opts.lyrics === "mine") {
      const keep = has && info[mine].lyrics ? mine : (info.find((p) => p.lyrics) || { k: -1 }).k;
      info.forEach((p) => { if (p.k !== keep) dropLyrics(p.el); });
      info.forEach((p) => { p.lyrics = p.k === keep && p.lyrics; });
    }

    if (opts.staves === "mine" && has) {
      info.forEach((p) => { if (p.k !== mine) { p.el.remove(); if (p.sp) p.sp.remove(); } });
      staves = [[{ part: mine, voices: [0, 99] }]];
    } else if (opts.staves === "pairs") {
      const gs = groups(info);
      staves = [];
      for (const g of gs) {
        if (g.length === 1) { staves.push([{ part: g[0].k, voices: [0, 99] }]); continue; }
        const owner = lyricOwner(g, mine);
        g.forEach((p) => { if (p !== owner) dropLyrics(p.el); });
        mergePair(doc, g[0], g[1]);
        staves.push([{ part: g[0].k, voices: [1, 4] }, { part: g[1].k, voices: [5, 8] }]);
      }
    } else if (opts.staves === "bigmine" && has) {
      info.forEach((p) => { if (p.k !== mine) shrink(doc, p.el, 70); });
    }
    addGroups(doc, info);
    return { xml: new XMLSerializer().serializeToString(doc), staves };
  }

  return { apply };
})();
