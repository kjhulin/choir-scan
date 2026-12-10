package com.cryptok.choirscanner.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PracticeScoreTest {
    private fun res(name: String) = javaClass.classLoader!!.getResourceAsStream(name)!!

    private val xmlHeader = """<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Alto</part-name></score-part></part-list><part id="P1">"""

    @Test fun readsBachChorale() {
        val s = res("bwv144.practice.musicxml").use { PracticeScore.parse(it) }
        assertEquals(listOf("Soprano", "Alto", "Tenor", "Bass"), s.voices.map { it.name })
        assertEquals(8, s.bars)
        assertEquals(25.0, s.length, 1e-9) // pickup bar of one beat, then 4/4
        assertEquals(1, s.verses)
        // Every voice fills the whole section
        for (v in s.voices) assertEquals(s.length, v.notes.last().end, 1e-9)
        // First soprano note: F#4 with the word "Was"
        val first = s.voices[0].notes[0]
        assertEquals(66, first.midi)
        assertEquals("Was", first.lyrics.single().text)
    }

    @Test fun placesEveryNoteOnTheScan() {
        val s = res("bwv144.practice.musicxml").use { PracticeScore.parse(it) }
        val map = ScanMap.parse(res("bwv144.positions.json").bufferedReader().readText(), s, 0)
        for (v in s.voices) for (n in v.notes) if (n.midi != null) assertNotNull("${v.name} ${n.start}", map.spot(v.id, n))
        // The moving line never goes backwards within a system
        val line = (0..250).mapNotNull { map.lineAt(it / 10.0) }
        for ((a, b) in line.zipWithNext()) if (a.system == b.system) assertTrue(b.x >= a.x - 0.01f)
        // A tap on a note seeks to it
        val n = s.voices[1].notes[5]
        val spot = map.spot("P2", n)!!
        assertEquals(n.start, map.seekTarget(spot.x, spot.y)!!, 1e-9)
        // A loop over bars 2-3 shades a span inside the first system that starts after bar 1
        val spans = map.spans(s.barStarts[1], s.barStarts[3])
        assertTrue(spans.isNotEmpty())
        val first = map.spans(0.0, s.barStarts[1]).values.first()
        assertTrue(spans.values.first().start > first.endInclusive)
    }

    @Test fun lineMovesThroughOpeningRests() {
        // Two bars of rest, then the first note at x=500 on a staff starting at x=100
        val xml = xmlHeader + """
            <measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
              <note><rest measure="yes"/><duration>4</duration></note></measure>
            <measure number="2"><note><rest measure="yes"/><duration>4</duration></note></measure>
            <measure number="3"><note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note></measure>
            </part></score-partwise>"""
        val s = PracticeScore.parse(xml.byteInputStream())
        val json = """{"image":[1000,400],"staffs":[{"system":0,"top":100,"bottom":140,"left":100,"right":900,"staves":1,"voices":["P1"]}],
            "notes":{"P1":[{"measure":2,"onset":0,"x":500,"y":120,"system":0}]}}"""
        val map = ScanMap.parse(json, s, 0)
        assertEquals(100f, map.lineAt(0.0)!!.x, 0.01f)
        assertEquals(300f, map.lineAt(4.0)!!.x, 0.01f)
        assertEquals(500f, map.lineAt(8.0)!!.x, 0.01f)
    }

    @Test fun tiesChordsAndRests() {
        val xml = xmlHeader + """
            <measure number="1"><attributes><divisions>2</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
              <note><rest/><duration>2</duration></note>
              <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><tie type="start"/></note>
              <note><chord/><pitch><step>E</step><alter>-1</alter><octave>4</octave></pitch><duration>4</duration></note>
            </measure>
            <measure number="2">
              <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><tie type="stop"/></note>
              <note><pitch><step>D</step><octave>4</octave></pitch><duration>4</duration></note>
            </measure></part></score-partwise>"""
        val s = PracticeScore.parse(xml.byteInputStream())
        assertEquals(3, s.beats)
        assertEquals(listOf(0.0, 3.0, 6.0), s.barStarts)
        val n = s.voices[0].notes
        assertEquals(listOf(null, 60, 63, 62), n.map { it.midi })
        assertEquals(3.0, n[1].dur, 1e-9) // tied C held into bar 2
        assertEquals(1.0, n[2].start, 1e-9) // chord note starts with the C
        assertEquals(4.0, n[3].start, 1e-9)
        assertEquals(62, s.noteAt(0, 4.5)?.midi)
    }

    @Test fun keyboardPartWithTwoLayers() {
        val xml = """<?xml version="1.0"?><score-partwise version="4.0"><part-list>
            <score-part id="P1"><part-name>Piano right hand</part-name><part-abbreviation>PnoR</part-abbreviation></score-part>
            </part-list><part id="P1">
            <measure number="1"><attributes><divisions>1</divisions><time><beats>2</beats><beat-type>4</beat-type></time></attributes>
              <note><pitch><step>E</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice></note>
              <note><pitch><step>F</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice></note>
              <backup><duration>2</duration></backup>
              <note><pitch><step>C</step><octave>5</octave></pitch><duration>2</duration><voice>2</voice></note>
            </measure></part></score-partwise>"""
        val s = PracticeScore.parse(xml.byteInputStream())
        val v = s.voices.single()
        assertEquals("PnoR", v.code)
        assertEquals("Piano", v.keyboard)
        assertEquals(2.0, s.length, 1e-9)
        assertEquals(listOf(0.0, 0.0, 1.0), v.notes.map { it.start })
        assertEquals(setOf(76, 72), v.notes.filter { it.start == 0.0 }.map { it.midi }.toSet())
    }

    @Test fun printedTempoSetsTheStart() {
        fun score(direction: String) = PracticeScore.parse(
            (xmlHeader + """
            <measure number="1"><attributes><divisions>1</divisions></attributes>$direction
              <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>
            </measure>
            <measure number="2"><direction><sound tempo="120"/></direction>
              <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>
            </measure></part></score-partwise>""").byteInputStream(),
        )
        val marked = score(
            """<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit>""" +
                """<per-minute>63</per-minute></metronome></direction-type><sound tempo="63"/></direction>""",
        )
        assertEquals(63.0, marked.tempo!!, 1e-9)
        assertEquals(63.0, startTempo(marked), 1e-9)
        val none = score("")
        assertEquals(null, none.tempo) // a later change doesn't count as the start
        assertEquals(DEFAULT_BPM, startTempo(none), 1e-9)
        assertEquals(MAX_BPM, startTempo(score("""<sound tempo="400"/>""")), 1e-9)
    }
}
