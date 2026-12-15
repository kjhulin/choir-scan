package com.cryptok.choirscanner.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/** A picked verse plays its own rhythm: re-sung tied notes and small (cue) notes printed for it. */
class VerseRhythmTest {
    private val head = """<?xml version="1.0"?><score-partwise version="4.0"><part-list>
        <score-part id="P1"><part-name>Soprano</part-name></score-part></part-list><part id="P1">"""

    private fun lyr(verse: Int, text: String) = """<lyric number="$verse"><syllabic>single</syllabic><text>$text</text></lyric>"""

    @Test fun tiedNoteIsSungAgainWhereTheVerseHasItsOwnSyllable() {
        // A half note tied to a quarter: verse 2 has "est" on the quarter ("deep-est"), verse 1 holds
        val xml = head + """
            <measure number="1"><attributes><divisions>1</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
              <note><pitch><step>A</step><octave>4</octave></pitch><duration>2</duration><tie type="start"/>${lyr(1, "prais")}${lyr(2, "deep")}</note>
              <note><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><tie type="stop"/>${lyr(2, "est")}</note>
            </measure></part></score-partwise>"""
        val s = PracticeScore.parse(xml.byteInputStream())
        assertTrue(s.hasVerseRhythm)
        assertEquals(listOf(3.0), s.voices[0].notes.map { it.dur })
        assertEquals(listOf(3.0), s.forVerse(1).voices[0].notes.map { it.dur })
        val v2 = s.forVerse(2).voices[0].notes
        assertEquals(listOf(2.0, 1.0), v2.map { it.dur })
        assertEquals(listOf(69, 69), v2.map { it.midi })
        assertSame(s, s.forVerse(0))
    }

    @Test fun cueNotesReplaceTheNormalNoteForTheirVerse() {
        // A whole note for verses 1 and 3; verse 2 sings two small quarters and a small half
        val xml = head + """
            <measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
              <note><pitch><step>A</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice>${lyr(1, "now")}${lyr(3, "all")}</note>
              <backup><duration>4</duration></backup>
              <note><cue/><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><voice>2</voice>${lyr(2, "his")}</note>
              <note><cue/><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><voice>2</voice>${lyr(2, "ho")}</note>
              <note><cue/><pitch><step>A</step><octave>4</octave></pitch><duration>2</duration><voice>2</voice>${lyr(2, "ly")}</note>
            </measure>
            <measure number="2">
              <note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice></note>
              <note><pitch><step>B</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice></note>
              <backup><duration>4</duration></backup>
              <forward><duration>2</duration><voice>2</voice></forward>
              <note><cue/><pitch><step>B</step><octave>4</octave></pitch><duration>1</duration><voice>2</voice>${lyr(3, "for")}</note>
              <note><cue/><pitch><step>B</step><octave>4</octave></pitch><duration>1</duration><voice>2</voice>${lyr(3, "the")}</note>
            </measure></part></score-partwise>"""
        val s = PracticeScore.parse(xml.byteInputStream())
        assertEquals(3, s.verses)
        assertTrue(s.hasVerseRhythm)
        assertEquals(listOf(0.0, 4.0), s.barStarts.dropLast(1))
        // Printed rhythm: the normal notes only
        assertEquals(listOf(4.0, 2.0, 2.0), s.voices[0].notes.map { it.dur })
        // Verse 1: no small notes of its own
        assertEquals(listOf(4.0, 2.0, 2.0), s.forVerse(1).voices[0].notes.map { it.dur })
        // Verse 2: three notes in bar 1, the printed bar 2
        val v2 = s.forVerse(2).voices[0].notes
        assertEquals(listOf(0.0, 1.0, 2.0, 4.0, 6.0), v2.map { it.start })
        assertEquals(listOf("his", "ho", "ly"), v2.take(3).map { it.lyrics.single().text })
        // Verse 3: the whole note, then G and two small quarters in place of the B
        val v3 = s.forVerse(3).voices[0].notes
        assertEquals(listOf(0.0, 4.0, 6.0, 7.0), v3.map { it.start })
        assertEquals(listOf(69, 67, 71, 71), v3.map { it.midi })
        assertEquals(8.0, s.forVerse(3).length, 1e-9)
    }

    @Test fun smallNotesCutANormalNoteThatRunsIntoThem() {
        // A whole note; verse 2's small notes start on beat 3 (two quarters)
        val xml = head + """
            <measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
              <note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice>${lyr(1, "Lord")}${lyr(2, "a")}</note>
              <backup><duration>4</duration></backup>
              <forward><duration>2</duration><voice>2</voice></forward>
              <note><cue/><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><voice>2</voice>${lyr(2, "lle")}</note>
              <note><cue/><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><voice>2</voice>${lyr(2, "lu")}</note>
            </measure></part></score-partwise>"""
        val v2 = PracticeScore.parse(xml.byteInputStream()).forVerse(2).voices[0].notes
        assertEquals(listOf(2.0, 1.0, 1.0), v2.map { it.dur })
    }

    @Test fun musicWithoutVerseRhythms() {
        val xml = head + """
            <measure number="1"><attributes><divisions>1</divisions></attributes>
              <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>${lyr(1, "a")}${lyr(2, "b")}</note>
            </measure></part></score-partwise>"""
        val s = PracticeScore.parse(xml.byteInputStream())
        assertFalse(s.hasVerseRhythm)
        assertEquals(s.voices[0].notes.map { it.start }, s.forVerse(2).voices[0].notes.map { it.start })
    }
}
