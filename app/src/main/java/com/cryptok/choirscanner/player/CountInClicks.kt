package com.cryptok.choirscanner.player

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * Soft metronome clicks for the count-in: a short, rounded wood-block tick made in code (no sound
 * file), higher and a little louder on the first beat of the bar. Mixed on top of the synth's output
 * by [PlayerEngine] and [TrackRenderer], so a played and an exported count-in sound the same.
 * Not thread safe: use it from the one thread that renders.
 */
class CountInClicks(rate: Int) {
    private val accent = tick(rate, ACCENT_HZ, ACCENT_PEAK)
    private val beat = tick(rate, BEAT_HZ, BEAT_PEAK)

    /** A sounding click: its samples and the frame of the current block where its first sample falls (negative once started). */
    private class Playing(val samples: FloatArray, var at: Int)
    private val playing = ArrayList<Playing>()

    /** Starts a click [atFrame] frames into the next block passed to [mix]. */
    fun start(accented: Boolean, atFrame: Int) {
        playing += Playing(if (accented) accent else beat, atFrame.coerceAtLeast(0))
    }

    /** Adds the sounding clicks to [buf] (16-bit stereo interleaved, [frames] frames) and moves on one block. */
    fun mix(buf: ShortArray, frames: Int) {
        if (playing.isEmpty()) return
        val it = playing.iterator()
        while (it.hasNext()) {
            val p = it.next()
            val from = maxOf(0, p.at)
            val to = minOf(frames, p.at + p.samples.size)
            for (f in from until to) {
                val v = (p.samples[f - p.at] * 32767f).roundToInt()
                val l = f * 2
                buf[l] = (buf[l] + v).coerceIn(-32768, 32767).toShort()
                buf[l + 1] = (buf[l + 1] + v).coerceIn(-32768, 32767).toShort()
            }
            p.at -= frames
            if (p.at + p.samples.size <= 0) it.remove()
        }
    }

    fun clear() = playing.clear()

    companion object {
        const val ACCENT_HZ = 1250.0
        const val BEAT_HZ = 880.0
        const val ACCENT_PEAK = 0.30f
        const val BEAT_PEAK = 0.20f
        const val SECONDS = 0.09

        /**
         * One tick: a sine with a slightly inharmonic overtone (the "wood"), a ~1 ms fade-in so it
         * doesn't pop, and a fast decay so it doesn't ring like a bell. Peak at [peak] of full scale.
         */
        fun tick(rate: Int, hz: Double, peak: Float): FloatArray {
            val n = (rate * SECONDS).toInt()
            val out = FloatArray(n) { i ->
                val t = i.toDouble() / rate
                val env = (1 - exp(-t / 0.0008)) * exp(-t / 0.014)
                val body = sin(2 * PI * hz * t) + 0.3 * sin(2 * PI * hz * 2.76 * t) * exp(-t / 0.005)
                (env * body).toFloat()
            }
            val max = out.maxOf { abs(it) }.takeIf { it > 0f } ?: 1f
            for (i in out.indices) out[i] = out[i] / max * peak
            return out
        }
    }
}
