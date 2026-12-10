package com.cryptok.choirscanner.player

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.OutputStream
import java.io.RandomAccessFile
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** File types a practice track can be exported as. [audio] ones are rendered with the player's sounds. */
enum class ExportFormat(val label: String, val ext: String, val mime: String, val audio: Boolean, val note: String) {
    Mp3("MP3", "mp3", "audio/mpeg", true, "Plays almost anywhere, including forScore."),
    M4a("M4A", "m4a", "audio/mp4", true, "Smaller at the same quality; plays on iPhone, iPad and Android."),
    Wav("WAV", "wav", "audio/wav", true, "Uncompressed, about 10 MB a minute."),
    Midi("MIDI", "mid", "audio/midi", false, "The notes, with your mix and tempo, for music apps and keyboards. forScore can't play it."),
    MusicXml("MusicXML", "musicxml", "application/vnd.recordare.musicxml+xml", false, "The notes as read, to open in MuseScore, Sibelius or Dorico. Leaves out the mix."),
    ;

    companion object {
        val DEFAULT = Mp3
        fun fromName(name: String?): ExportFormat = entries.firstOrNull { it.name == name } ?: DEFAULT
    }
}

/**
 * What to put in an exported track: the player's settings at the moment of export.
 * [volumes] per voice (0..1), [bpm] the tempo slider, [from] and [to] in quarters (the loop or the whole section).
 */
data class TrackSettings(
    val volumes: List<Float>,
    val instrument: Instrument,
    val bpm: Double,
    val countIn: Boolean,
    val from: Double,
    val to: Double,
)

/** The synth calls the offline renderer needs; TinySoundFont on the phone, a fake in tests. */
interface SynthOut {
    fun preset(ch: Int, preset: Int)
    fun volume(ch: Int, v: Float)
    fun noteOn(ch: Int, key: Int, vel: Float)
    fun noteOff(ch: Int, key: Int)
    fun allOff()
    fun render(buf: ShortArray, frames: Int)
}

/** Where rendered 16-bit stereo audio goes: a WAV, MP3 or M4A file. */
interface PcmSink {
    fun write(buf: ShortArray, frames: Int)
    fun close()
}

/**
 * Renders a practice track the way [PlayerEngine] plays it (same notes, count-in, tempo changes,
 * per-voice volume and sound), but as fast as the synth can go instead of in real time.
 */
class TrackRenderer(private val score: PracticeScore, private val s: TrackSettings, val rate: Int = 44100) {
    private val block = 256
    private val clickSound = CountInClicks(rate) // the same soft clicks as the player

    private class Ev(val q: Double, val on: Boolean, val ch: Int, val key: Int)

    private val events: List<Ev> = score.voices.flatMapIndexed { ch, v ->
        v.notes.filter { it.midi != null && it.end > s.from + 1e-9 && it.start < s.to - 1e-9 }.flatMap { n ->
            listOf(Ev(maxOf(n.start, s.from), true, ch, n.midi!!), Ev(minOf(n.end - 0.02, s.to - 0.02), false, ch, n.midi))
        }
    }.sortedWith(compareBy<Ev>({ it.q }, { it.on }))

    private val clicks = if (s.countIn) score.beats else 0

    /** Seconds of audio (count-in, music and the last notes dying away), for progress and tests. */
    fun seconds(): Double {
        var t = clicks * score.beatLength * 60.0 / (s.bpm * score.tempoMap.factorAt(s.from))
        var q = s.from
        val dq = 1.0 / 64
        while (q < s.to) {
            t += dq * 60.0 / (s.bpm * score.tempoMap.factorAt(q))
            q += dq
        }
        return t + TAIL_SECONDS
    }

    /** Renders the whole track into [sink]; [progress] gets 0..1; [checkCancelled] may throw to stop. */
    fun render(synth: SynthOut, sink: PcmSink, progress: (Float) -> Unit = {}, checkCancelled: () -> Unit = {}) {
        for (ch in score.voices.indices) {
            synth.preset(ch, voicePreset(score.voices[ch], s.instrument))
            synth.volume(ch, s.volumes.getOrElse(ch) { 1f }.coerceIn(0f, 1f))
        }
        synth.allOff()
        clickSound.clear()

        val buf = ShortArray(block * 2)
        val beatQ = score.beatLength
        val startQ = s.from - clicks * beatQ
        var q = startQ
        val clickTimes = (0 until clicks).map { s.from - (clicks - it) * beatQ }
        var nextClick = 0
        var idx = 0
        val sounding = HashSet<Pair<Int, Int>>()
        val span = (s.to - startQ).coerceAtLeast(1e-6)
        var blocks = 0
        while (q < s.to) {
            val step = s.bpm * score.tempoMap.factorAt(maxOf(q, s.from)) / 60.0 / rate
            val blockEnd = q + step * block
            while (nextClick < clickTimes.size && clickTimes[nextClick] < blockEnd) {
                clickSound.start(nextClick == 0, ((clickTimes[nextClick] - q) / step).toInt())
                nextClick++
            }
            while (idx < events.size && events[idx].q < blockEnd) {
                val e = events[idx++]
                if (e.on) {
                    synth.noteOn(e.ch, e.key, 0.75f)
                    sounding += e.ch to e.key
                } else {
                    synth.noteOff(e.ch, e.key)
                    sounding -= e.ch to e.key
                }
            }
            synth.render(buf, block)
            clickSound.mix(buf, block)
            sink.write(buf, block)
            q = blockEnd
            if (++blocks % 64 == 0) {
                checkCancelled()
                progress(((q - startQ) / span).toFloat().coerceIn(0f, 1f))
            }
        }
        // Let the last notes die away naturally
        for ((ch, key) in sounding) synth.noteOff(ch, key)
        var tail = (TAIL_SECONDS * rate).toInt()
        while (tail > 0) {
            synth.render(buf, block)
            clickSound.mix(buf, block)
            sink.write(buf, block)
            tail -= block
        }
        synth.allOff()
        progress(1f)
    }

    companion object {
        const val TAIL_SECONDS = 1.5
    }
}

/** A 16-bit stereo WAV file; the header's sizes are filled in on [close]. */
class WavWriter(private val file: File, private val rate: Int, private val channels: Int = 2) : PcmSink {
    private val out = file.outputStream().buffered(1 shl 16)
    private var dataBytes = 0L
    private val bytes = ByteArray(4096 * 4)

    init {
        out.write(ByteArray(44))
    }

    override fun write(buf: ShortArray, frames: Int) {
        val n = frames * channels
        var i = 0
        while (i < n) {
            val chunk = minOf(n - i, bytes.size / 2)
            for (k in 0 until chunk) {
                val v = buf[i + k].toInt()
                bytes[2 * k] = v.toByte()
                bytes[2 * k + 1] = (v shr 8).toByte()
            }
            out.write(bytes, 0, chunk * 2)
            i += chunk
        }
        dataBytes += n * 2L
    }

    override fun close() {
        out.close()
        RandomAccessFile(file, "rw").use { f ->
            val h = ByteArrayOutputStream()
            fun str(t: String) = h.write(t.toByteArray(Charsets.US_ASCII))
            fun u32(v: Long) { for (k in 0 until 4) h.write(((v shr (8 * k)) and 0xff).toInt()) }
            fun u16(v: Int) { h.write(v and 0xff); h.write((v shr 8) and 0xff) }
            str("RIFF"); u32(36 + dataBytes); str("WAVE")
            str("fmt "); u32(16); u16(1); u16(channels); u32(rate.toLong()); u32(rate.toLong() * channels * 2); u16(channels * 2); u16(16)
            str("data"); u32(dataBytes)
            f.seek(0)
            f.write(h.toByteArray())
        }
    }
}

/**
 * Writes a practice track as a Standard MIDI File (type 1): a tempo track that follows the
 * slider and the printed tempo changes, an optional count-in bar on the drum channel, and one
 * track per voice with its sound (General MIDI) and volume from the player's mix.
 */
object MidiWriter {
    const val PPQ = 480

    /** General MIDI programs for the player's sounds. */
    fun gmProgram(voice: Voice, sung: Instrument): Int = when (voice.keyboard) {
        "Piano" -> 0
        "Organ" -> 19
        else -> when (sung) {
            Instrument.Piano -> 0
            Instrument.Organ -> 19 // Church organ
            Instrument.Strings -> 48 // String ensemble
            Instrument.Flute -> 73
        }
    }

    /** Channel for voice [i]: 0..15 skipping 9 (drums); null past the 15 a file can hold. */
    fun channel(i: Int): Int? = (if (i < 9) i else i + 1).takeIf { it <= 15 }

    fun write(score: PracticeScore, s: TrackSettings, title: String, out: OutputStream) {
        val clicks = if (s.countIn) score.beats else 0
        val offset = clicks * score.beatLength
        fun tick(q: Double): Long = ((q - s.from + offset) * PPQ).roundToInt().toLong().coerceAtLeast(0)
        val endTick = tick(s.to)

        val tracks = ArrayList<ByteArray>()
        // Tempo track
        tracks += Track().apply {
            meta(0, 0x03, title.toByteArray(Charsets.UTF_8))
            val denomPow = (31 - Integer.numberOfLeadingZeros(score.beatType.coerceAtLeast(1)))
            meta(0, 0x58, byteArrayOf(score.beats.toByte(), denomPow.toByte(), 24, 8))
            var last = s.bpm * score.tempoMap.factorAt(s.from)
            tempo(0, last)
            val dq = 1.0 / 8
            var q = s.from + dq
            while (q < s.to) {
                val bpm = s.bpm * score.tempoMap.factorAt(q)
                if (abs(bpm - last) / last > 0.005) {
                    tempo(tick(q), bpm)
                    last = bpm
                }
                q += dq
            }
            end(endTick)
        }.bytes()
        // Count-in on the drum channel: high wood block on the first beat, low on the others
        if (clicks > 0) tracks += Track().apply {
            meta(0, 0x03, "Count-in".toByteArray())
            for (b in 0 until clicks) {
                val t = (b * score.beatLength * PPQ).roundToInt().toLong()
                val key = if (b == 0) 76 else 77
                event(t, byteArrayOf(0x99.toByte(), key.toByte(), 80))
                event(t + PPQ / 8, byteArrayOf(0x89.toByte(), key.toByte(), 0))
            }
            end(endTick)
        }.bytes()
        // One track per voice
        score.voices.forEachIndexed { i, v ->
            val ch = channel(i) ?: return@forEachIndexed
            tracks += Track().apply {
                meta(0, 0x03, v.name.toByteArray(Charsets.UTF_8))
                event(0, byteArrayOf((0xC0 or ch).toByte(), gmProgram(v, s.instrument).toByte()))
                // GM players turn CC7 into gain roughly as (value/127)^2; the player's volume is linear gain
                val vol = (127 * sqrt(s.volumes.getOrElse(i) { 1f }.coerceIn(0f, 1f).toDouble())).roundToInt()
                event(0, byteArrayOf((0xB0 or ch).toByte(), 7, vol.toByte()))
                val notes = v.notes.filter { it.midi != null && it.end > s.from + 1e-9 && it.start < s.to - 1e-9 }
                class E(val t: Long, val on: Boolean, val key: Int)
                val evs = notes.flatMap { n ->
                    val on = tick(maxOf(n.start, s.from))
                    val off = maxOf(on + 1, tick(minOf(n.end, s.to) - 0.02))
                    listOf(E(on, true, n.midi!!), E(off, false, n.midi))
                }.sortedWith(compareBy<E>({ it.t }, { it.on }))
                for (e in evs) {
                    event(e.t, if (e.on) byteArrayOf((0x90 or ch).toByte(), e.key.toByte(), 95)
                    else byteArrayOf((0x80 or ch).toByte(), e.key.toByte(), 0))
                }
                end(endTick)
            }.bytes()
        }

        val o = ByteArrayOutputStream()
        o.write("MThd".toByteArray()); o.u32(6); o.u16(1); o.u16(tracks.size); o.u16(PPQ)
        for (t in tracks) {
            o.write("MTrk".toByteArray()); o.u32(t.size.toLong()); o.write(t)
        }
        out.write(o.toByteArray())
    }

    private fun ByteArrayOutputStream.u32(v: Long) { for (k in 3 downTo 0) write(((v shr (8 * k)) and 0xff).toInt()) }
    private fun ByteArrayOutputStream.u16(v: Int) { write((v shr 8) and 0xff); write(v and 0xff) }

    /** One MTrk's events, written with delta times; events must come in time order. */
    private class Track {
        private val o = ByteArrayOutputStream()
        private var now = 0L

        fun event(t: Long, data: ByteArray) {
            val at = maxOf(t, now)
            vlq(at - now)
            now = at
            o.write(data)
        }

        fun meta(t: Long, type: Int, data: ByteArray) {
            val at = maxOf(t, now)
            vlq(at - now)
            now = at
            o.write(0xFF); o.write(type); vlq(data.size.toLong()); o.write(data)
        }

        fun tempo(t: Long, bpm: Double) {
            val us = (60_000_000.0 / bpm).roundToInt().coerceIn(1, 0xFFFFFF)
            meta(t, 0x51, byteArrayOf((us shr 16).toByte(), (us shr 8).toByte(), us.toByte()))
        }

        fun end(t: Long) = meta(t, 0x2F, ByteArray(0))

        private fun vlq(v: Long) {
            var buffer = v and 0x7F
            var rest = v shr 7
            while (rest > 0) {
                buffer = (buffer shl 8) or 0x80 or (rest and 0x7F)
                rest = rest shr 7
            }
            while (true) {
                o.write((buffer and 0xFF).toInt())
                if (buffer and 0x80 != 0L) buffer = buffer shr 8 else break
            }
        }

        fun bytes(): ByteArray = o.toByteArray()
    }
}

/** A file name for an exported track: the section's title and what the mix is, without characters file systems refuse. */
fun trackFileName(title: String, mix: String?, bars: String?, format: ExportFormat): String {
    val parts = listOfNotNull(title.ifBlank { "Practice track" }, mix?.takeIf { format != ExportFormat.MusicXml }, bars)
    val base = parts.joinToString(" - ").replace(Regex("""[\\/:*?"<>|\u0000-\u001f]"""), "_").trim().take(120)
    return "$base.${format.ext}"
}
