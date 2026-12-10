package com.cryptok.choirscanner.player

import org.json.JSONObject
import java.io.File
import kotlin.math.abs

/**
 * Where the notes of a practice section sit on its scan (crop.png), from positions.json.
 * Positions are stored against full.musicxml bars, so [startBar] shifts them onto the section.
 */
class ScanMap(
    val width: Float,
    val height: Float,
    /** Vertical extent of each system (all its staves), by system number. */
    val systems: Map<Int, ClosedFloatingPointRange<Float>>,
    /** Note positions per part id, keyed to the practice score's timeline. */
    val notes: Map<String, List<Spot>>,
    /** Every placed note of every voice, ordered by time; drives the moving line. */
    val timeline: List<Spot>,
    /** Gap between two staff lines on the scan (pixels), about a notehead's height; 0 if unknown. */
    val space: Float = 0f,
    /** Where the staves of each system start (left edge, pixels), by system number. */
    val lefts: Map<Int, Float> = emptyMap(),
) {
    /** [conf] is how sure the reader was of the note (0-1); below 0.8 counts as unsure (choirscan/candidates.py). */
    data class Spot(val q: Double, val x: Float, val y: Float, val system: Int, val conf: Float = 1f)

    /** Position of a note of a part, or null if the scan has none for it. */
    fun spot(partId: String, note: PNote): Spot? =
        notes[partId]?.firstOrNull { abs(it.q - note.start) < 1e-6 }

    /** The moving line: x between the placed beats around time q, on their system. */
    fun lineAt(q: Double): Spot? {
        if (timeline.isEmpty()) return null
        val i = timeline.indexOfLast { it.q <= q + 1e-9 }
        if (i < 0) {
            // Before the first sung note (an intro's bars of rest): from the start of its line to the note
            val first = timeline.first()
            val left = lefts[first.system] ?: return first
            if (first.q <= 0.0 || left >= first.x) return first
            val f = (q / first.q).coerceIn(0.0, 1.0).toFloat()
            return Spot(q, left + (first.x - left) * f, first.y, first.system)
        }
        val a = timeline[i]
        val b = timeline.getOrNull(i + 1) ?: return a
        if (b.system != a.system || b.q <= a.q || b.x < a.x) return a
        val f = ((q - a.q) / (b.q - a.q)).coerceIn(0.0, 1.0).toFloat()
        return Spot(q, a.x + (b.x - a.x) * f, a.y, a.system)
    }

    /** Horizontal extent, per system, of the placed notes sounding in [from, to). Shades a loop. */
    fun spans(from: Double, to: Double): Map<Int, ClosedFloatingPointRange<Float>> =
        timeline.filter { it.q >= from - 1e-9 && it.q < to - 1e-9 }
            .groupBy { it.system }
            .mapValues { (_, g) -> g.minOf { it.x }..g.maxOf { it.x } }

    /** Time of the placed beat nearest to a tap on the scan (image pixels). */
    fun seekTarget(x: Float, y: Float): Double? {
        val system = systems.entries.minByOrNull { (_, r) ->
            when {
                y < r.start -> r.start - y
                y > r.endInclusive -> y - r.endInclusive
                else -> 0f
            }
        }?.key ?: return null
        return timeline.filter { it.system == system }.minByOrNull { abs(it.x - x) }?.q
    }

    companion object {
        fun load(file: File, score: PracticeScore, startBar: Int): ScanMap? =
            if (!file.exists()) null else runCatching { parse(file.readText(), score, startBar) }.getOrNull()

        fun parse(json: String, score: PracticeScore, startBar: Int): ScanMap {
            val o = JSONObject(json)
            val img = o.getJSONArray("image")
            val systems = HashMap<Int, ClosedFloatingPointRange<Float>>()
            val staffs = o.getJSONArray("staffs")
            val gaps = ArrayList<Float>()
            val lefts = HashMap<Int, Float>()
            for (i in 0 until staffs.length()) {
                val s = staffs.getJSONObject(i)
                // A single 5-line staff spans four gaps from its top line to its bottom line
                if (s.optInt("staves", 1) == 1) gaps.add(((s.getDouble("bottom") - s.getDouble("top")) / 4).toFloat())
                val sys = s.getInt("system")
                if (s.has("left")) {
                    val l = s.getDouble("left").toFloat()
                    lefts[sys] = minOf(lefts[sys] ?: l, l)
                }
                val top = s.getDouble("top").toFloat()
                val bottom = s.getDouble("bottom").toFloat()
                val r = systems[sys]
                systems[sys] = if (r == null) top..bottom else minOf(r.start, top)..maxOf(r.endInclusive, bottom)
            }
            val notes = HashMap<String, List<Spot>>()
            val all = ArrayList<Spot>()
            val byPart = o.getJSONObject("notes")
            for (pid in byPart.keys()) {
                val arr = byPart.getJSONArray(pid)
                val list = ArrayList<Spot>()
                for (i in 0 until arr.length()) {
                    val n = arr.getJSONObject(i)
                    val m = n.getInt("measure") - startBar
                    if (m < 0 || m >= score.bars) continue
                    val q = score.barStarts[m] + n.getDouble("onset")
                    list.add(Spot(q, n.getDouble("x").toFloat(), n.getDouble("y").toFloat(), n.getInt("system"), n.optDouble("conf", 1.0).toFloat()))
                }
                notes[pid] = list
                all.addAll(list)
            }
            // One point per (time, system): the average x of the voices placed there
            val timeline = all.groupBy { Pair(Math.round(it.q * 1000), it.system) }.map { (_, g) ->
                Spot(g[0].q, g.map { it.x }.average().toFloat(), g.map { it.y }.average().toFloat(), g[0].system)
            }.sortedWith(compareBy({ it.q }, { it.system }))
            val space = gaps.filter { it > 0f }.sorted().let { if (it.isEmpty()) 0f else it[it.size / 2] }
            return ScanMap(img.getDouble(0).toFloat(), img.getDouble(1).toFloat(), systems, notes, timeline, space, lefts)
        }
    }
}
