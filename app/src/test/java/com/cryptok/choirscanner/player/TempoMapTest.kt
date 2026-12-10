package com.cryptok.choirscanner.player

import org.junit.Assert.assertEquals
import org.junit.Test

class TempoMapTest {
    private val bars = (0..8).map { it * 4.0 } // eight bars of 4/4

    @Test fun ritSlowsGraduallyAndATempoReturns() {
        val map = TempoMap(
            listOf(TempoMark(0.0, TempoKind.Set, 80.0), TempoMark(8.0, TempoKind.Rit), TempoMark(24.0, TempoKind.ATempo)),
            bars, 80.0,
        )
        assertEquals(1.0, map.factorAt(4.0), 1e-9)
        assertEquals(1.0, map.factorAt(8.0), 1e-9)
        assertEquals(0.875, map.factorAt(12.0), 1e-9) // halfway through two bars of rit.
        assertEquals(0.75, map.factorAt(20.0), 1e-9) // held after the rit.
        assertEquals(1.0, map.factorAt(24.0), 1e-9) // a tempo
        assertEquals(1.0, map.factorAt(30.0), 1e-9)
    }

    @Test fun newTempoAndTempoPrimo() {
        val map = TempoMap(
            listOf(TempoMark(0.0, TempoKind.Set, 60.0), TempoMark(8.0, TempoKind.Set, 120.0), TempoMark(16.0, TempoKind.Primo)),
            bars, 60.0,
        )
        assertEquals(1.0, map.factorAt(7.9), 1e-9)
        assertEquals(2.0, map.factorAt(8.0), 1e-9)
        assertEquals(1.0, map.factorAt(16.0), 1e-9)
    }

    @Test fun ritStopsAtTheNextMarkAndAccelSpeedsUp() {
        val map = TempoMap(listOf(TempoMark(4.0, TempoKind.Rit), TempoMark(6.0, TempoKind.Set, 100.0), TempoMark(16.0, TempoKind.Accel)), bars, 80.0)
        assertEquals(0.75, map.factorAt(5.999), 1e-3)
        assertEquals(1.25, map.factorAt(6.0), 1e-9)
        assertEquals(1.5625, map.factorAt(24.0), 1e-9)
        assertEquals(true, map.changes)
        assertEquals(false, TempoMap(emptyList(), bars, 80.0).changes)
    }

    @Test fun wordsForChanges() {
        assertEquals(TempoKind.Rit, TempoKind.fromWords("rit."))
        assertEquals(TempoKind.Rit, TempoKind.fromWords("rall. poco a poco"))
        assertEquals(TempoKind.Rit, TempoKind.fromWords("molto rallentando"))
        assertEquals(TempoKind.Accel, TempoKind.fromWords("accel."))
        assertEquals(TempoKind.ATempo, TempoKind.fromWords("a tempo"))
        assertEquals(TempoKind.Primo, TempoKind.fromWords("Tempo I"))
        assertEquals(TempoKind.Slower, TempoKind.fromWords("Meno mosso"))
        assertEquals(TempoKind.Faster, TempoKind.fromWords("Più mosso"))
        assertEquals(null, TempoKind.fromWords("Andante tranquillo"))
    }

    @Test fun readsChangesFromTheScore() {
        val xml = """<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>S</part-name></score-part><score-part id="P2"><part-name>A</part-name></score-part></part-list>""" +
            listOf("P1", "P2").joinToString("") { id ->
                """<part id="$id"><measure number="1"><attributes><divisions>1</divisions></attributes>
                <direction><direction-type><words>Andante</words></direction-type><sound tempo="72"/></direction>
                <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note></measure>
                <measure number="2"><note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note>
                <direction><direction-type><words>rit.</words></direction-type></direction>
                <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note></measure></part>"""
            } + "</score-partwise>"
        val s = PracticeScore.parse(xml.byteInputStream())
        assertEquals(listOf(TempoMark(0.0, TempoKind.Set, 72.0), TempoMark(6.0, TempoKind.Rit)), s.tempoMarks)
        assertEquals(72.0, s.tempo!!, 1e-9)
        assertEquals(0.75, s.tempoMap.factorAt(8.0), 1e-9)
    }
}
