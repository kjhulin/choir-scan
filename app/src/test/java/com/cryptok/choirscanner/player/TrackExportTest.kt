package com.cryptok.choirscanner.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.File

class TrackExportTest {
    private fun score(): PracticeScore =
        javaClass.classLoader!!.getResourceAsStream("bwv144.practice.musicxml")!!.use { PracticeScore.parse(it) }

    private fun settings(s: PracticeScore, countIn: Boolean = true, from: Double = 0.0, to: Double = s.length) =
        TrackSettings(List(s.voices.size) { if (it == 1) 1f else 0.3f }, Instrument.Piano, 120.0, countIn, from, to)

    /** Counts what the renderer asks of the synth, without making sound. */
    private class FakeSynth : SynthOut {
        val ons = ArrayList<Pair<Int, Int>>()
        var offs = 0
        var frames = 0L
        val volumes = HashMap<Int, Float>()
        override fun preset(ch: Int, preset: Int) {}
        override fun volume(ch: Int, v: Float) { volumes[ch] = v }
        override fun noteOn(ch: Int, key: Int, vel: Float) { ons += ch to key }
        override fun noteOff(ch: Int, key: Int) { offs++ }
        override fun allOff() {}
        override fun render(buf: ShortArray, frames: Int) { buf.fill(0, 0, frames * 2); this.frames += frames }
    }

    private class CountSink : PcmSink {
        var frames = 0L
        var closed = false
        /** Frame numbers where sound starts after at least a tenth of a second of silence. */
        val onsets = ArrayList<Long>()
        private var lastLoud = -100_000L
        override fun write(buf: ShortArray, frames: Int) {
            for (f in 0 until frames) if (kotlin.math.abs(buf[f * 2].toInt()) > 300) {
                val at = this.frames + f
                if (at - lastLoud > 4410) onsets += at
                lastLoud = at
            }
            this.frames += frames
        }
        override fun close() { closed = true }
    }

    @Test
    fun rendersEveryNoteOnceWithCountIn() {
        val s = score()
        val synth = FakeSynth()
        val sink = CountSink()
        val r = TrackRenderer(s, settings(s), 44100)
        r.render(synth, sink)
        val notes = s.voices.sumOf { v -> v.notes.count { it.midi != null } }
        // Count-in clicks are mixed in by the renderer, not played on a synth channel
        assertEquals(notes, synth.ons.size)
        assertEquals(s.beats, sink.onsets.size)
        val beatFrames = s.beatLength * 60.0 / 120.0 * 44100
        sink.onsets.forEachIndexed { i, at -> assertTrue("click $i at $at", kotlin.math.abs(at - i * beatFrames) < 64) }
        assertEquals(1f, synth.volumes[1])
        assertEquals(0.3f, synth.volumes[0])
        // Length matches the tempo: within a block or two of the computed duration
        val expected = r.seconds() * 44100
        assertTrue("frames ${sink.frames} vs $expected", kotlin.math.abs(sink.frames - expected) < 2048)
    }

    @Test
    fun countInClickIsSoftAndShort() {
        val accent = CountInClicks.tick(44100, CountInClicks.ACCENT_HZ, CountInClicks.ACCENT_PEAK)
        assertEquals(CountInClicks.ACCENT_PEAK, accent.maxOf { kotlin.math.abs(it) }, 1e-4f)
        assertTrue("fades in", kotlin.math.abs(accent[0]) < 0.01f)
        // Nearly gone (below -30 dB of its peak) well before the next beat even at a fast tempo
        val tail = accent.copyOfRange((0.06 * 44100).toInt(), accent.size)
        assertTrue(tail.maxOf { kotlin.math.abs(it) } < CountInClicks.ACCENT_PEAK * 0.03f)
    }

    @Test
    fun loopRangeOnlyHasItsBars() {
        val s = score()
        val from = s.barStarts[2]
        val to = s.barStarts[4]
        val synth = FakeSynth()
        TrackRenderer(s, settings(s, countIn = false, from = from, to = to)).render(synth, CountSink())
        val expected = s.voices.sumOf { v -> v.notes.count { it.midi != null && it.end > from + 1e-9 && it.start < to - 1e-9 } }
        assertEquals(expected, synth.ons.size)
        assertTrue(expected > 0)
    }

    @Test
    fun midiFileIsWellFormed() {
        val s = score()
        val out = ByteArrayOutputStream()
        MidiWriter.write(s, settings(s), "BWV 144", out)
        val b = out.toByteArray()
        assertEquals("MThd", String(b, 0, 4))
        fun u16(i: Int) = ((b[i].toInt() and 0xff) shl 8) or (b[i + 1].toInt() and 0xff)
        fun u32(i: Int) = (u16(i).toLong() shl 16) or u16(i + 2).toLong()
        assertEquals(1, u16(8))
        val tracks = u16(10)
        assertEquals(2 + s.voices.size, tracks) // tempo + count-in + voices
        assertEquals(MidiWriter.PPQ, u16(12))
        var i = 14
        var noteOns = 0
        repeat(tracks) {
            assertEquals("MTrk", String(b, i, 4))
            val len = u32(i + 4).toInt()
            val t = b.copyOfRange(i + 8, i + 8 + len)
            // Every track ends with End of Track
            assertEquals(listOf(0xFF, 0x2F, 0x00), t.takeLast(3).map { it.toInt() and 0xff })
            for (k in 0 until t.size - 2) {
                val st = t[k].toInt() and 0xff
                if (st in 0x90..0x9F && (t[k + 2].toInt() and 0xff) == 95) noteOns++
            }
            i += 8 + len
        }
        assertEquals(b.size, i)
        assertTrue(noteOns >= s.voices.sumOf { v -> v.notes.count { it.midi != null } })
    }

    @Test
    fun channelsSkipDrums() {
        assertEquals(8, MidiWriter.channel(8))
        assertEquals(10, MidiWriter.channel(9))
        assertEquals(15, MidiWriter.channel(14))
        assertEquals(null, MidiWriter.channel(15))
    }

    @Test
    fun wavHeaderHasSizes() {
        val f = File.createTempFile("track", ".wav")
        try {
            val w = WavWriter(f, 44100)
            w.write(ShortArray(512) { (it * 10).toShort() }, 256)
            w.close()
            val b = f.readBytes()
            assertEquals(44 + 1024, b.size)
            assertEquals("RIFF", String(b, 0, 4))
            assertEquals("WAVE", String(b, 8, 4))
            fun le32(i: Int) = (0 until 4).sumOf { (b[i + it].toLong() and 0xff) shl (8 * it) }
            assertEquals(36L + 1024, le32(4))
            assertEquals(1024L, le32(40))
            assertEquals(44100L, le32(24))
        } finally {
            f.delete()
        }
    }

    @Test
    fun fileNames() {
        assertEquals("Ding Dong Merrily - Alto louder.mp3", trackFileName("Ding Dong Merrily", "Alto louder", null, ExportFormat.Mp3))
        assertEquals("A_B - All parts - bars 5-12.mid", trackFileName("A/B", "All parts", "bars 5-12", ExportFormat.Midi))
        assertEquals("Song.musicxml", trackFileName("Song", "Alto only", null, ExportFormat.MusicXml))
        assertFalse(trackFileName("What? \"x\"", null, null, ExportFormat.Wav).contains("?"))
        assertEquals(ExportFormat.Mp3, ExportFormat.fromName(null))
        assertEquals(ExportFormat.M4a, ExportFormat.fromName("M4a"))
    }
}
