package com.cryptok.choirscanner.player

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import java.util.concurrent.ConcurrentLinkedQueue

/**
 * Plays a [PracticeScore] with TinySoundFont through an AudioTrack. Each voice gets its own
 * MIDI channel so it can be made louder, softer or silent. Time is kept in quarter notes so
 * the tempo can change while playing. All synth calls happen on the audio thread.
 */
class PlayerEngine(context: Context, private val score: PracticeScore) {
    private val rate = 44100
    private val block = 256
    private val clicks = CountInClicks(rate)

    private val synth: Long = run {
        val bytes = context.assets.open("soundfont/instruments.sf2").use { it.readBytes() }
        Tsf.nativeLoad(bytes, rate).also { require(it != 0L) { "Couldn't load the instrument sounds" } }
    }

    private val track: AudioTrack = run {
        val min = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_16BIT)
        AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(rate).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
            .setBufferSizeInBytes(maxOf(min, block * 4 * 4))
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
    }

    // Note events, sorted by time with note-offs before note-ons at the same time
    private class Ev(val q: Double, val on: Boolean, val ch: Int, val key: Int)
    @Volatile private var events: List<Ev> = eventsOf(score)

    private fun eventsOf(s: PracticeScore): List<Ev> = s.voices.flatMapIndexed { ch, v ->
        v.notes.filter { it.midi != null }.flatMap { n ->
            listOf(Ev(n.start, true, ch, n.midi!!), Ev(n.end - 0.02, false, ch, n.midi))
        }
    }.sortedWith(compareBy<Ev>({ it.q }, { it.on }))

    /**
     * Plays the same music timed another way (one verse's rhythm, see [PracticeScore.forVerse]):
     * same parts and bars, other notes. Takes effect at once, also while playing.
     */
    fun setNotes(timed: PracticeScore) {
        events = eventsOf(timed)
    }

    /** Quarter notes per minute: the tempo printed at the start of the section, else [DEFAULT_BPM]. */
    @Volatile var bpm = startTempo(score)
    @Volatile var countIn = true
    private val tempoMap = score.tempoMap
    @Volatile var loop: ClosedFloatingPointRange<Double>? = null
    @Volatile var playing = false
        private set
    /** Called on the audio thread when playback reaches the end (not when looping). */
    var onFinished: (() -> Unit)? = null

    private val commands = ConcurrentLinkedQueue<() -> Unit>()
    private var thread: Thread? = null
    @Volatile private var stopRequested = false

    // Map from frames handed to the AudioTrack to score time, for the on-screen position
    private val ringSize = 1024
    private val ringFrame = LongArray(ringSize)
    private val ringQ = DoubleArray(ringSize)
    private val ringStep = DoubleArray(ringSize)
    @Volatile private var ringCount = 0L
    @Volatile private var startQ = 0.0
    @Volatile private var pausedQ = 0.0

    private fun presetFor(voice: Int, sung: Instrument): Int = voicePreset(score.voices[voice], sung)

    init {
        for (ch in score.voices.indices) {
            Tsf.nativeChannelPreset(synth, ch, presetFor(ch, Instrument.Piano))
            Tsf.nativeChannelVolume(synth, ch, Level.Soft.volume)
        }
    }

    fun setInstrument(i: Instrument) {
        preset = i.preset
        commands.add { for (ch in score.voices.indices) Tsf.nativeChannelPreset(synth, ch, presetFor(ch, i)) }
    }

    private val pitchChannel = 64
    @Volatile private var preset = Instrument.Piano.preset

    /** Sounds one note for about a second and a half, to give a singer their starting pitch. Ignored while playing. */
    fun sound(midi: Int) {
        if (playing) return
        stopRequested = true
        thread?.join(1000)
        stopRequested = false
        track.pause()
        track.flush()
        track.play()
        thread = Thread({ preview(midi) }, "choir-pitch").apply { start() }
    }

    private fun preview(midi: Int) {
        val buf = ShortArray(block * 2)
        while (true) commands.poll()?.invoke() ?: break
        Tsf.nativeAllOff(synth)
        Tsf.nativeChannelPreset(synth, pitchChannel, preset)
        Tsf.nativeChannelVolume(synth, pitchChannel, 1f)
        Tsf.nativeNoteOn(synth, pitchChannel, midi, 0.9f)
        val held = rate * 3 / 2
        var done = 0
        var released = false
        while (done < held + rate / 2 && !stopRequested) {
            if (!released && done >= held) {
                Tsf.nativeNoteOff(synth, pitchChannel, midi)
                released = true
            }
            Tsf.nativeRender(synth, buf, block)
            var off = 0
            while (off < buf.size && !stopRequested) {
                val w = track.write(buf, off, buf.size - off)
                if (w < 0) return
                off += w
            }
            done += block
        }
        Tsf.nativeAllOff(synth)
    }

    fun setLevel(voice: Int, level: Level) = commands.add { Tsf.nativeChannelVolume(synth, voice, level.volume) }

    /** Sets a voice's volume directly, from 0 (silent) to 1 (loud), for the per-part volume bars. */
    fun setVolume(voice: Int, volume: Float) = commands.add { Tsf.nativeChannelVolume(synth, voice, volume.coerceIn(0f, 1f)) }

    /** Score time now being heard, in quarters. Negative during the count-in. */
    fun position(): Double {
        if (!playing) return pausedQ
        val n = ringCount
        if (n == 0L) return startQ
        val head = track.playbackHeadPosition.toLong() and 0xffffffffL
        var i = n - 1
        val oldest = maxOf(0L, n - ringSize)
        while (i > oldest && ringFrame[(i % ringSize).toInt()] > head) i--
        val k = (i % ringSize).toInt()
        return ringQ[k] + (head - ringFrame[k]).coerceAtLeast(0) * ringStep[k]
    }

    fun play(from: Double = pausedQ, withCountIn: Boolean = countIn) {
        if (playing) return
        stopRequested = true // a run that ended on its own, or a starting pitch
        thread?.join(1000)
        thread = null
        track.pause()
        val begin = from.coerceIn(0.0, score.length)
        startQ = begin
        stopRequested = false
        playing = true
        ringCount = 0
        track.flush()
        track.play()
        thread = Thread({ run(begin, if (withCountIn) score.beats else 0) }, "choir-player").apply {
            priority = Thread.MAX_PRIORITY
            start()
        }
    }

    fun pause() {
        if (!playing) return
        val q = position()
        stop()
        pausedQ = if (q < startQ) startQ else q.coerceAtMost(score.length)
    }

    fun seek(q: Double) {
        val was = playing
        if (was) stop()
        pausedQ = q.coerceIn(0.0, score.length)
        if (was) play(pausedQ, withCountIn = false)
    }

    private fun stop() {
        stopRequested = true
        thread?.join(1000)
        thread = null
        track.pause()
        track.flush()
        playing = false
    }

    fun release() {
        stop()
        track.release()
        Tsf.nativeClose(synth)
    }

    private fun run(begin: Double, clicks: Int) {
        val buf = ShortArray(block * 2)
        // Count-in clicks before the start, one bar of beats
        val beatQ = score.beatLength
        var q = begin - clicks * beatQ
        val clickTimes = (0 until clicks).map { begin - (clicks - it) * beatQ }
        var nextClick = 0
        var events = this.events
        var idx = events.indexOfFirst { it.q >= begin - 1e-9 }.let { if (it < 0) events.size else it }
        var frames = 0L
        Tsf.nativeAllOff(synth)
        this.clicks.clear()
        while (!stopRequested) {
            while (true) commands.poll()?.invoke() ?: break
            if (this.events !== events) {
                // Another verse's rhythm: carry on from here with its notes
                events = this.events
                Tsf.nativeAllOff(synth)
                idx = events.indexOfFirst { it.q >= q - 1e-9 }.let { if (it < 0) events.size else it }
            }
            // quarters per frame; the printed tempo changes scale the set tempo
            val step = bpm * tempoMap.factorAt(maxOf(q, begin)) / 60.0 / rate
            val blockEnd = q + step * block

            while (nextClick < clickTimes.size && clickTimes[nextClick] < blockEnd) {
                this.clicks.start(nextClick == 0, ((clickTimes[nextClick] - q) / step).toInt())
                nextClick++
            }
            while (idx < events.size && events[idx].q < blockEnd) {
                val e = events[idx++]
                if (e.on) Tsf.nativeNoteOn(synth, e.ch, e.key, 0.75f) else Tsf.nativeNoteOff(synth, e.ch, e.key)
            }
            Tsf.nativeRender(synth, buf, block)
            this.clicks.mix(buf, block)

            val k = (ringCount % ringSize).toInt()
            ringFrame[k] = frames
            ringQ[k] = q
            ringStep[k] = step
            ringCount = ringCount + 1

            var off = 0
            while (off < buf.size && !stopRequested) {
                val w = track.write(buf, off, buf.size - off)
                if (w < 0) { stopRequested = true; break }
                off += w
            }
            frames += block
            q = blockEnd

            val l = loop
            if (l != null && q >= l.endInclusive) {
                Tsf.nativeAllOff(synth)
                q = l.start
                idx = events.indexOfFirst { it.q >= q - 1e-9 }.let { if (it < 0) events.size else it }
            } else if (l == null && q >= score.length + 0.5) {
                // Let the last notes ring briefly, then stop
                pausedQ = 0.0
                stopRequested = true
                playing = false
                Tsf.nativeAllOff(synth)
                onFinished?.invoke()
            }
        }
        Tsf.nativeAllOff(synth)
    }
}
