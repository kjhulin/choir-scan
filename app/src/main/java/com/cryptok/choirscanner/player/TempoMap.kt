package com.cryptok.choirscanner.player

/** What a printed tempo mark does to the speed. */
enum class TempoKind {
    /** A new tempo, with its number (`<sound tempo>`). */
    Set,
    /** rit., rall., allargando: slowing down over the next bar or two. */
    Rit,
    /** accel., stringendo: speeding up over the next bar or two. */
    Accel,
    /** a tempo: back to the tempo before the rit. or accel. */
    ATempo,
    /** Tempo I: back to the first tempo. */
    Primo,
    /** meno mosso: a little slower from here. */
    Slower,
    /** più mosso: a little faster from here. */
    Faster;

    companion object {
        private val RIT = Regex("""^(poco |molto |un poco )?(rit|ritard|ritardando|riten|ritenuto|rall|rallentando|allarg|allargando)\b""")
        private val ACCEL = Regex("""^(poco |molto )?(accel|accelerando|string|stringendo)\b""")

        /** The change printed words like "rit." or "a tempo" ask for, if any. */
        fun fromWords(words: String): TempoKind? {
            val w = words.trim().lowercase()
            return when {
                RIT.containsMatchIn(w) -> Rit
                ACCEL.containsMatchIn(w) -> Accel
                w.startsWith("a tempo") -> ATempo
                Regex("""^tempo (i|1|primo)\b""").containsMatchIn(w) -> Primo
                Regex("""^(poco )?meno mosso""").containsMatchIn(w) -> Slower
                Regex("""^(poco )?pi[uùü] mosso""").containsMatchIn(w) -> Faster
                else -> null
            }
        }
    }
}

/** A tempo mark at time [q] (quarters from the section's start); [bpm] for [TempoKind.Set]. */
data class TempoMark(val q: Double, val kind: TempoKind, val bpm: Double = 0.0)

/**
 * The speed of the player through a section, as a factor of the tempo the player is set to
 * (which starts as the printed tempo at the section's start, [reference]). Moving the tempo
 * slider scales everything; the printed changes keep their proportions.
 *
 * A new tempo jumps there; rit. slows to [RIT] of the speed and accel. speeds up to [ACCEL]
 * of it, gradually until the next mark or over [RAMP_BARS] bars; a tempo goes back to the
 * speed before them, Tempo I to the first one; meno/più mosso are a little slower/faster.
 */
class TempoMap(marks: List<TempoMark>, barStarts: List<Double>, reference: Double) {
    // Points of a piecewise-linear factor: before the first it is 1; two points at one time make a jump
    private val qs: DoubleArray
    private val fs: DoubleArray

    init {
        val q = ArrayList<Double>()
        val f = ArrayList<Double>()
        fun point(at: Double, factor: Double) { q.add(at); f.add(factor) }
        val sorted = marks.sortedBy { it.q }
        val end = barStarts.lastOrNull() ?: 0.0
        var now = 1.0 // the factor reached so far
        var held = 1.0 // the tempo a tempo returns to
        var first: Double? = null
        point(0.0, 1.0)
        for ((i, m) in sorted.withIndex()) {
            fun jump(to: Double) { point(m.q, now); now = to.coerceIn(0.2, 5.0); point(m.q, now) }
            when (m.kind) {
                TempoKind.Set -> {
                    val to = m.bpm / reference
                    if (first == null) first = to
                    jump(to); held = now
                }
                TempoKind.ATempo -> jump(held)
                TempoKind.Primo -> { jump(first ?: 1.0); held = now }
                TempoKind.Slower -> { jump(now * SLOWER); held = now }
                TempoKind.Faster -> { jump(now * FASTER); held = now }
                TempoKind.Rit, TempoKind.Accel -> {
                    // Gradually, until the next mark or RAMP_BARS bars on
                    var bar = 0
                    while (bar + 1 < barStarts.size && barStarts[bar + 1] <= m.q + 1e-9) bar++
                    val barsOn = barStarts.getOrElse(bar + RAMP_BARS) { end }
                    val next = sorted.getOrNull(i + 1)?.q ?: Double.MAX_VALUE
                    var stop = minOf(barsOn, next, end)
                    if (stop <= m.q + 1e-6) stop = m.q + 2.0
                    point(m.q, now)
                    now *= if (m.kind == TempoKind.Rit) RIT else ACCEL
                    point(stop, now)
                }
            }
        }
        qs = q.toDoubleArray()
        fs = f.toDoubleArray()
    }

    /** True when the section has any change of speed after its start. */
    val changes: Boolean get() = fs.any { kotlin.math.abs(it - 1.0) > 1e-6 }

    /** The speed factor at time [q]. */
    fun factorAt(q: Double): Double {
        // Last point at or before q
        var lo = 0
        var hi = qs.size - 1
        if (q < qs[0]) return fs[0]
        while (lo < hi) {
            val mid = (lo + hi + 1) / 2
            if (qs[mid] <= q) lo = mid else hi = mid - 1
        }
        if (lo + 1 >= qs.size) return fs[lo]
        val span = qs[lo + 1] - qs[lo]
        if (span <= 1e-9) return fs[lo + 1]
        return fs[lo] + (fs[lo + 1] - fs[lo]) * (q - qs[lo]) / span
    }

    companion object {
        const val RIT = 0.75
        const val ACCEL = 1.25
        const val SLOWER = 0.85
        const val FASTER = 1.15
        const val RAMP_BARS = 2
    }
}
