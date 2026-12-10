package com.cryptok.choirscanner.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class BarChoicesTest {
    private fun res(name: String) = javaClass.classLoader!!.getResourceAsStream(name)!!.bufferedReader().readText()

    private val practice = res("bwv144.practice.musicxml")

    private fun note(step: String, octave: Int, dur: Int, type: String, dot: Boolean = false, word: String = "x") =
        "<note><pitch><step>$step</step><octave>$octave</octave></pitch><duration>$dur</duration><type>$type</type>" +
            (if (dot) "<dot/>" else "") + "<voice>1</voice><lyric number=\"1\"><syllabic>single</syllabic><text>$word</text></lyric></note>"

    /** Soprano bar 2 (index 1): as read A B A ?, and a reading with a dotted quarter and an eighth. */
    private fun candidates(): String {
        val asRead = "<measure number=\"2\">" + note("A", 4, 2, "quarter", word = "mein") + note("B", 4, 2, "quarter", word = "Gott") +
            note("A", 4, 2, "quarter") + note("G", 4, 2, "quarter") + "</measure>"
        val other = "<measure number=\"2\">" + note("A", 4, 3, "quarter", dot = true, word = "mein") + note("C", 5, 1, "eighth", word = "Gott") +
            note("A", 4, 2, "quarter") + note("G", 4, 2, "quarter") + "</measure>"
        val bar = JSONObject().put("part", "P1").put("measure", 1).put("conf", 0.4)
            .put("box", JSONObject().put("system", 0).put("x0", 400).put("x1", 800).put("y0", 141).put("y1", 300)
                .put("view", JSONObject().put("x0", 380).put("y0", 100).put("x1", 830).put("y1", 420)))
            .put(
                "readings",
                JSONArray()
                    .put(JSONObject().put("score", 0.5).put("label", "As read").put("xml", asRead))
                    .put(JSONObject().put("score", 0.3).put("label", "dotted quarter note instead of quarter note").put("xml", other)),
            )
        val outside = JSONObject(bar.toString()).put("measure", 40)
        return JSONObject().put("version", 1).put("bars", JSONArray().put(bar).put(outside)).toString()
    }

    private fun bars() = BarChoices.parse(candidates(), 0, 8, listOf("P1", "P2", "P3", "P4"))

    @Test fun readsTheViewToShow() {
        assertEquals(BarChoices.View(380f, 100f, 830f, 420f), bars()[0].box?.view)
        val old = BarChoices.parse(candidates().replace("\"view\"", "\"other\""), 0, 8, listOf("P1"))
        assertEquals(null, old[0].box?.view)
    }

    @Test fun keepsOnlyBarsOfTheSection() {
        val b = bars()
        assertEquals(1, b.size)
        assertEquals("P1:1", b[0].key)
        assertEquals(2, b[0].readings.size)
        assertEquals(400f, b[0].box!!.x0, 1e-3f)
    }

    @Test fun miniScoreIsOnePlayableBar() {
        val b = bars()[0]
        val xml = BarChoices.miniScore(practice, 0, b, 1)
        val s = PracticeScore.parse(xml.byteInputStream())
        assertEquals(1, s.voices.size)
        assertEquals("Soprano", s.voices[0].name)
        assertEquals(1, s.bars)
        assertEquals(listOf(1.5, 0.5, 1.0, 1.0), s.voices[0].notes.map { it.end - it.start })
        // The key and clef in force come along
        assertTrue(xml.contains("<key>") && xml.contains("<clef>"))
    }

    @Test fun choosingAReadingReplacesTheBar() {
        val b = bars()[0]
        val out = BarChoices.apply(practice, 0, b, 1)
        val before = PracticeScore.parse(practice.byteInputStream())
        val s = PracticeScore.parse(out.byteInputStream())
        assertEquals(before.length, s.length, 1e-9)
        val bar2 = s.voices[0].notes.filter { it.start >= s.barStarts[1] - 1e-9 && it.start < s.barStarts[2] - 1e-9 }
        assertEquals(listOf(1.5, 0.5, 1.0, 1.0), bar2.map { it.end - it.start })
        assertEquals(72, bar2[1].midi)
        // The other parts are untouched
        for (i in 1 until 4) assertEquals(before.voices[i].notes.map { it.midi }, s.voices[i].notes.map { it.midi })
        // Positions follow the new onsets and count as checked
        val pos = JSONObject(BarChoices.positionsAfter(res("bwv144.positions.json"), out, 0, b))
        val placed = pos.getJSONObject("notes").getJSONArray("P1").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
            .filter { it.getInt("measure") == 1 }
        assertEquals(listOf(0.0, 1.5, 2.0, 3.0), placed.map { it.getDouble("onset") })
        assertTrue(placed.all { it.getDouble("conf") == 1.0 })
        // Choosing "as read" again gives the notes back
        val back = PracticeScore.parse(BarChoices.apply(out, 0, b, 0).byteInputStream())
        assertEquals(before.voices[0].notes.map { it.end - it.start }, back.voices[0].notes.map { it.end - it.start })
    }

    @Test fun checksRoundTrip() {
        val c = mapOf("P1:1" to 2, "P3:5" to BarChoices.NONE)
        assertEquals(c, BarChoices.readChecks(BarChoices.writeChecks(c)))
        assertEquals(emptyMap<String, Int>(), BarChoices.readChecks(null))
    }
}
