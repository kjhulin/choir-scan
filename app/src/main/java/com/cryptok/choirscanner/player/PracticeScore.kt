package com.cryptok.choirscanner.player

import org.w3c.dom.Element
import java.io.File
import java.io.InputStream
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.abs

/** One lyric syllable under a note. verse is the MusicXML lyric number (1-based). */
data class Lyric(val verse: Int, val text: String, val syllabic: String)

/**
 * A note (or rest, when [midi] is null) of one voice. Times are in quarter notes:
 * [start] from the beginning of the section, [onset] from the start of its bar.
 * [measure] is the 0-based bar index inside the practice section.
 */
data class PNote(
    val start: Double,
    val dur: Double,
    val midi: Int?,
    val measure: Int,
    val onset: Double,
    val lyrics: List<Lyric>,
) {
    val end get() = start + dur
}

/** One part. [code] is the layout code (T, PnoR, ...) from its part-abbreviation, if any. */
data class Voice(val id: String, val name: String, val notes: List<PNote>, val code: String = "") {
    /** Piano for a piano hand, Organ for organ hands and pedals, null for a sung part. */
    val keyboard: String? get() = when {
        code.startsWith("Pno") -> "Piano"
        code.startsWith("Org") || code == "Ped" -> "Organ"
        else -> null
    }
}

/** A note (or rest) as written in the file, before ties are joined. Times in quarters; [onset] from the bar start. */
internal class Raw(
    val measure: Int, val onset: Double, var dur: Double, val midi: Int?,
    val tieStart: Boolean, val tieStop: Boolean, val lyrics: List<Lyric>,
    /** A small note printed for one verse's rhythm (MusicXML `<cue/>`). */
    val cue: Boolean = false,
)

/**
 * The practice MusicXML (one part per voice, or per keyboard hand) as timed notes. Only what the player needs:
 * pitches, durations, ties, chords, rests and lyrics. Repeats are played straight through.
 */
class PracticeScore(
    val voices: List<Voice>,
    /** Start of each bar, in quarters; one extra entry at the end holds the total length. */
    val barStarts: List<Double>,
    val beats: Int,
    val beatType: Int,
    /** Tempo marks and changes printed in the section (`<sound tempo>` and words like "rit."), in time order. */
    val tempoMarks: List<TempoMark> = emptyList(),
    /** The notes as read from the file, to time them again for one verse ([forVerse]). */
    private val source: Source? = null,
    /** The verse these voices are timed for, 0 for the printed rhythm. */
    val verse: Int = 0,
) {
    /** Quarter notes per minute printed at the start of the section, if the scan read one. */
    val tempo: Double? get() = tempoMarks.firstOrNull { it.q < 1e-6 && it.kind == TempoKind.Set }?.bpm

    /** How the printed changes speed up or slow down the player, relative to the starting tempo. */
    val tempoMap: TempoMap by lazy { TempoMap(tempoMarks, barStarts, tempo ?: DEFAULT_BPM) }
    val length get() = barStarts.last()
    val bars get() = barStarts.size - 1
    val verses: Int = source?.verses ?: (voices.flatMap { v -> v.notes.flatMap { n -> n.lyrics.map { it.verse } } }.maxOrNull() ?: 0)

    /**
     * The same music timed for one verse: where that verse has its own syllable under a tied note,
     * the note is sung again, and small (cue) notes printed for that verse's rhythm are sung in
     * place of the normal notes they go with. Verse 0 is the printed rhythm.
     */
    fun forVerse(verse: Int): PracticeScore {
        val src = source ?: return this
        val v = if (verse in 1..verses) verse else 0
        if (v == this.verse) return this
        return PracticeScore(timeVoices(src, barStarts, v), barStarts, beats, beatType, tempoMarks, src, v)
    }

    /** Whether some verse is timed differently from the printed rhythm (a re-sung tied note or cue notes). */
    val hasVerseRhythm: Boolean get() = source?.parts?.any { (_, raws) ->
        raws.any { r -> r.cue || (r.tieStop && r.lyrics.isNotEmpty()) }
    } ?: false

    /** The file's notes per part, before ties are joined. */
    class Source internal constructor(
        internal val parts: List<Pair<String, List<Raw>>>,
        internal val names: Map<String, String>,
        internal val codes: Map<String, String>,
        internal val verses: Int,
    )

    /** Quarter notes per counted beat (1 in 4/4, 0.5 in 6/8, 2 in 2/2). */
    val beatLength get() = 4.0 / beatType

    fun barAt(q: Double): Int {
        var i = 0
        while (i + 1 < barStarts.size - 1 && barStarts[i + 1] <= q + 1e-9) i++
        return i
    }

    /** The sounding note (or rest) of a voice at time q. */
    fun noteAt(voice: Int, q: Double): PNote? =
        voices.getOrNull(voice)?.notes?.lastOrNull { it.start <= q + 1e-9 && q < it.end - 1e-9 }

    companion object {
        fun load(file: File): PracticeScore = file.inputStream().use { parse(it) }

        private val STEPS = mapOf('C' to 0, 'D' to 2, 'E' to 4, 'F' to 5, 'G' to 7, 'A' to 9, 'B' to 11)

        private fun Element.child(name: String): Element? {
            var n = firstChild
            while (n != null) {
                if (n is Element && n.tagName == name) return n
                n = n.nextSibling
            }
            return null
        }

        private fun Element.children(name: String? = null): List<Element> {
            val out = ArrayList<Element>()
            var n = firstChild
            while (n != null) {
                if (n is Element && (name == null || n.tagName == name)) out.add(n)
                n = n.nextSibling
            }
            return out
        }

        private fun Element.text(name: String): String? = child(name)?.textContent?.trim()

        /**
         * Times each part's notes for [verse] (0: the printed rhythm). Tied notes are joined, except
         * where the verse has its own syllable on the tied-to note. A run of cue notes is sung only
         * in the verses whose lyrics sit under it; there it takes the place of the normal notes that
         * start under it, and a normal note running into it is cut short.
         */
        private fun timeVoices(src: Source, starts: List<Double>, verse: Int): List<Voice> = src.parts.map { (id, all) ->
            // Runs of cue notes, bar by bar, one note right after the other
            val runs = ArrayList<Triple<Int, ClosedFloatingPointRange<Double>, Set<Int>>>()
            val cues = all.filter { it.cue }.sortedWith(compareBy({ it.measure }, { it.onset }))
            var i = 0
            while (i < cues.size) {
                var j = i
                while (j + 1 < cues.size && cues[j + 1].measure == cues[i].measure &&
                    abs(cues[j + 1].onset - (cues[j].onset + cues[j].dur)) < 1e-6
                ) j++
                val run = cues.subList(i, j + 1)
                runs.add(Triple(cues[i].measure, run.first().onset..(run.last().onset + run.last().dur), run.flatMap { r -> r.lyrics.map { it.verse } }.toSet()))
                i = j + 1
            }
            val sung = runs.filter { verse > 0 && verse in it.third }
            val raws = ArrayList<Raw>()
            for (r in all) {
                val mine = sung.filter { it.first == r.measure }
                if (r.cue) {
                    if (mine.any { r.onset >= it.second.start - 1e-6 && r.onset < it.second.endInclusive - 1e-6 }) raws.add(r)
                    continue
                }
                if (mine.any { r.onset >= it.second.start - 1e-6 && r.onset < it.second.endInclusive - 1e-6 }) continue
                val cut = mine.filter { r.onset < it.second.start - 1e-6 && r.onset + r.dur > it.second.start + 1e-6 }
                    .minOfOrNull { it.second.start }
                raws.add(if (cut == null) r else Raw(r.measure, r.onset, cut - r.onset, r.midi, false, r.tieStop, r.lyrics))
            }
            raws.sortWith(compareBy({ it.measure }, { it.onset }))
            val notes = ArrayList<PNote>()
            // Open ties by pitch, so a tied note extends the earlier one instead of re-striking
            val open = HashMap<Int, Int>()
            for (r in raws) {
                val start = starts[r.measure] + r.onset
                val ownSyllable = verse > 0 && r.lyrics.any { it.verse == verse }
                if (r.midi != null && r.tieStop && !ownSyllable) {
                    val idx = open[r.midi]
                    if (idx != null && abs(notes[idx].end - start) < 1e-6) {
                        val prev = notes[idx]
                        notes[idx] = prev.copy(dur = prev.dur + r.dur, lyrics = prev.lyrics + r.lyrics)
                        if (!r.tieStart) open.remove(r.midi)
                        continue
                    }
                }
                notes.add(PNote(start, r.dur, r.midi, r.measure, r.onset, r.lyrics))
                if (r.midi != null) {
                    if (r.tieStart) open[r.midi] = notes.size - 1 else open.remove(r.midi)
                }
            }
            notes.sortBy { it.start }
            Voice(id, src.names[id] ?: id, notes, src.codes[id] ?: "")
        }

        fun parse(input: InputStream): PracticeScore {
            val f = DocumentBuilderFactory.newInstance()
            f.isNamespaceAware = false
            f.isValidating = false
            runCatching { f.setFeature("http://apache.org/xml/features/nonvalidating/load-external-dtd", false) }
            val doc = f.newDocumentBuilder().apply { setEntityResolver { _, _ -> org.xml.sax.InputSource(java.io.StringReader("")) } }.parse(input)
            val root = doc.documentElement

            val names = HashMap<String, String>()
            val codes = HashMap<String, String>()
            root.child("part-list")?.children("score-part")?.forEach { sp ->
                names[sp.getAttribute("id")] = sp.text("part-name") ?: sp.getAttribute("id")
                sp.text("part-abbreviation")?.let { codes[sp.getAttribute("id")] = it }
            }

            var beats = 4
            var beatType = 4
            var timeSeen = false
            val rawTempos = ArrayList<Triple<Int, Double, TempoMark>>() // bar, onset in bar, mark (q unset)
            val parts = ArrayList<Pair<String, List<Raw>>>()
            val barLengths = ArrayList<Double>() // max content length per bar over all parts
            val barNominal = ArrayList<Double>()

            for (part in root.children("part")) {
                var divisions = 1.0
                var nominal = 4.0
                val raws = ArrayList<Raw>()
                for ((m, measure) in part.children("measure").withIndex()) {
                    var pos = 0.0
                    var maxPos = 0.0
                    var lastStart = 0.0
                    for (el in measure.children()) {
                        when (el.tagName) {
                            "attributes" -> {
                                el.text("divisions")?.toDoubleOrNull()?.let { if (it > 0) divisions = it }
                                el.child("time")?.let { t ->
                                    val b = t.text("beats")?.toIntOrNull()
                                    val bt = t.text("beat-type")?.toIntOrNull()
                                    if (b != null && bt != null && b > 0 && bt > 0) {
                                        nominal = b * 4.0 / bt
                                        if (!timeSeen) { beats = b; beatType = bt; timeSeen = true }
                                    }
                                }
                            }
                            "backup" -> pos -= (el.text("duration")?.toDoubleOrNull() ?: 0.0) / divisions
                            "forward" -> {
                                pos += (el.text("duration")?.toDoubleOrNull() ?: 0.0) / divisions
                                maxPos = maxOf(maxPos, pos)
                            }
                            "direction", "sound" -> {
                                val sound = if (el.tagName == "sound") el else el.child("sound")
                                val bpm = sound?.getAttribute("tempo")?.toDoubleOrNull()?.takeIf { it > 0 }
                                val words = if (el.tagName == "direction") {
                                    el.children("direction-type").flatMap { it.children("words") }.joinToString(" ") { it.textContent }
                                } else ""
                                val mark = when {
                                    bpm != null -> TempoMark(0.0, TempoKind.Set, bpm)
                                    else -> TempoKind.fromWords(words)?.let { TempoMark(0.0, it) }
                                }
                                if (mark != null) rawTempos.add(Triple(m, pos, mark))
                            }
                            "note" -> {
                                if (el.child("grace") != null) continue
                                val dur = (el.text("duration")?.toDoubleOrNull() ?: 0.0) / divisions
                                val isChord = el.child("chord") != null
                                val start = if (isChord) lastStart else pos
                                val midi = el.child("pitch")?.let { p ->
                                    val step = p.text("step")?.firstOrNull()?.let { STEPS[it.uppercaseChar()] } ?: return@let null
                                    val octave = p.text("octave")?.toIntOrNull() ?: return@let null
                                    val alter = p.text("alter")?.toDoubleOrNull()?.toInt() ?: 0
                                    (octave + 1) * 12 + step + alter
                                }
                                val ties = el.children("tie").map { it.getAttribute("type") }
                                val lyrics = el.children("lyric").mapNotNull { l ->
                                    val text = l.children("text").joinToString("") { it.textContent }.trim()
                                    if (text.isEmpty()) null
                                    else Lyric(l.getAttribute("number").toIntOrNull() ?: 1, text, l.text("syllabic") ?: "single")
                                }
                                raws.add(Raw(m, start, dur, midi, "start" in ties, "stop" in ties, lyrics, el.child("cue") != null))
                                if (!isChord) {
                                    lastStart = pos
                                    pos += dur
                                }
                                maxPos = maxOf(maxPos, pos)
                            }
                        }
                    }
                    while (barLengths.size <= m) { barLengths.add(0.0); barNominal.add(nominal) }
                    barLengths[m] = maxOf(barLengths[m], maxPos)
                    barNominal[m] = nominal
                }
                parts.add(part.getAttribute("id") to raws)
            }

            val starts = ArrayList<Double>()
            var t = 0.0
            for (i in barLengths.indices) {
                starts.add(t)
                t += if (barLengths[i] > 1e-9) barLengths[i] else barNominal[i]
            }
            starts.add(t)

            val verses = parts.maxOfOrNull { (_, raws) -> raws.maxOfOrNull { r -> r.lyrics.maxOfOrNull { it.verse } ?: 0 } ?: 0 } ?: 0
            val source = Source(parts, names, codes, verses)
            val voices = timeVoices(source, starts, 0)
            // The same mark is often printed over every staff: keep one
            val tempoMarks = ArrayList<TempoMark>()
            for ((m, onset, mark) in rawTempos.sortedBy { starts[it.first] + it.second }) {
                val placed = mark.copy(q = starts[m] + onset)
                if (tempoMarks.none { it.kind == placed.kind && abs(it.q - placed.q) < 0.5 }) tempoMarks.add(placed)
            }
            return PracticeScore(voices, starts, beats, beatType, tempoMarks, source)
        }
    }
}

/** Tempo the player starts at when the score has none printed, in quarter notes per minute. */
const val DEFAULT_BPM = 80.0
const val MIN_BPM = 40.0
const val MAX_BPM = 240.0

/** The tempo to start a section at: the one printed at its start (as read by the scan), else [DEFAULT_BPM]. */
fun startTempo(score: PracticeScore): Double = score.tempo?.coerceIn(MIN_BPM, MAX_BPM) ?: DEFAULT_BPM
