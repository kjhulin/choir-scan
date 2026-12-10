package com.cryptok.choirscanner.data

import org.json.JSONArray
import kotlin.math.max
import kotlin.math.min

/**
 * Works out the name of the song, to name a new practice section and the file it's shared as.
 *
 * The score is tried first: the title is the biggest text near the top of the first page,
 * roughly centred. When there is none (a photo from the middle of the piece, a cover with
 * nothing but a logo) the file name is cleaned up instead, e.g.
 * "Do-You-Hear-What-I-Hear-Acapella-Satb.Pdf" becomes "Do You Hear What I Hear".
 *
 * eBook PDFs (a hymnal split into songs) can print a navigation bar across the top of every page,
 * "Home | Table of Contents | 1–299 | 300–599 | Indexes", in bigger letters than the title: lines
 * made mostly of such links and page ranges are skipped.
 */
object SongTitle {
    data class Word(val text: String, val left: Int, val top: Int, val right: Int, val bottom: Int) {
        val height get() = bottom - top
    }

    /** The song's name, from the first page's OCR words ([wordsJson], see Recognizer.readWords) or else [fileName]. */
    fun guess(wordsJson: String?, pageWidth: Int, pageHeight: Int, fileName: String?): String? =
        wordsJson?.let { runCatching { fromWords(parse(it), pageWidth, pageHeight) }.getOrNull() }
            ?: fromFileName(fileName)

    fun parse(json: String): List<Word> {
        val a = JSONArray(json)
        return (0 until a.length()).map { i ->
            val o = a.getJSONObject(i)
            Word(o.getString("text"), o.getInt("left"), o.getInt("top"), o.getInt("right"), o.getInt("bottom"))
        }
    }

    private class Line(val words: MutableList<Word>) {
        val top get() = words.minOf { it.top }
        val bottom get() = words.maxOf { it.bottom }
        val left get() = words.minOf { it.left }
        val right get() = words.maxOf { it.right }
        val height get() = words.map { it.height }.sorted()[words.size / 2]
        val text get() = words.sortedBy { it.left }.joinToString(" ") { it.text }

        /** How big the type looks. A line in capitals (or small caps, "SERVANT SONG") has no letters
         *  reaching below the line, so its boxes are shorter than those of ordinary words in the same type. */
        val size: Float get() {
            val letters = text.filter { it.isLetter() }
            return if (letters.isNotEmpty() && letters.none { it.isLowerCase() }) height * CAPS_BOOST else height.toFloat()
        }
    }

    /** The title printed on a page: a hymnal's numbered heading ("242 SING OF MARY") at the top, or else
     *  the tallest line of words in the top part of the page, well above the usual text size. */
    fun fromWords(words: List<Word>, pageWidth: Int, pageHeight: Int): String? {
        val usable = words.filter { it.height > 0 && it.text.isNotBlank() }
        if (usable.isEmpty() || pageWidth <= 0 || pageHeight <= 0) return null
        val typical = usable.map { it.height }.sorted()[usable.size / 2]
        numberedHeading(usable, pageHeight, typical)?.let { return it }
        val lines = lines(usable.filter { it.top < pageHeight * TOP_PART })
            .filter { looksLikeTitle(it, pageWidth) }
            .sortedByDescending { it.size }
        val best = lines.firstOrNull() ?: return null
        if (best.size < typical * BIGGER_THAN_TEXT) return null
        // A title set over two lines: another line just as big, right above or below
        val parts = mutableListOf(best)
        for (other in lines.drop(1)) {
            if (other.size < best.size * 0.8f) break
            val gap = min(kotlin.math.abs(other.top - parts.maxOf { it.bottom }), kotlin.math.abs(parts.minOf { it.top } - other.bottom))
            if (gap < best.height) parts.add(other)
            if (parts.size == 3) break
        }
        return clean(parts.sortedBy { it.top }.joinToString(" ") { it.text })
    }

    /**
     * A printed hymnal's heading: the song number, then the title right after it on the same line,
     * "242 SING OF MARY", as the first text on the page (over the left end of the music, not centred,
     * and in small caps hardly bigger than the lyrics). The number is left out of the name.
     * A number far from the title (Glory & Praise prints "541" at the left and the title centred)
     * is left to the usual rule.
     */
    private fun numberedHeading(words: List<Word>, pageHeight: Int, typical: Int): String? {
        for (num in words.filter { it.top < pageHeight * TOP_PART }.sortedBy { it.top }) {
            val m = SONG_NUMBER.matchEntire(num.text.trim()) ?: continue
            val nh = num.height
            if (nh < typical * 0.9f) continue
            // The title's words, one after another to the right of the number, on its line
            val band = (num.top - 0.3f * nh)..(num.bottom + 0.3f * nh)
            val chain = mutableListOf<String>()
            m.groupValues[2].takeIf { it.isNotEmpty() }?.let(chain::add)
            var right = num.right
            for (w in words.filter { it !== num && it.left >= num.left && (it.top + it.bottom) / 2f in band }.sortedBy { it.left }) {
                if (w.left < right - nh / 2) continue
                if (w.left - right > (if (chain.isEmpty()) 2f else 3f) * nh) break
                if (w.height < 0.5f * nh) continue
                chain.add(w.text)
                right = w.right
            }
            val title = chain.joinToString(" ")
            if (title.count { it.isLetter() } < 3) continue
            // Nothing but an eBook's links above it: otherwise it's a bar or verse number further down
            val above = lines(words.filter { it.bottom <= num.top }).filter { l -> l.text.count { it.isLetter() } >= 3 && !isNavigation(l) }
            if (above.isNotEmpty()) return null
            val lower = title.lowercase()
            if (NOT_TITLES.any { lower.startsWith(it) } || COPYRIGHT.containsMatchIn(title)) return null
            return clean(title)
        }
        return null
    }

    /** Words grouped into lines: overlapping in height, of similar size, without a wide gap between them. */
    private fun lines(words: List<Word>): List<Line> {
        val lines = mutableListOf<Line>()
        for (w in words.sortedBy { it.left }) {
            val line = lines.firstOrNull { l ->
                val overlap = min(l.bottom, w.bottom) - max(l.top, w.top)
                val h = max(l.height, w.height)
                overlap > 0.5f * min(l.height, w.height) &&
                    min(l.height, w.height) > 0.7f * h &&
                    w.left - l.right < 3 * h
            }
            if (line != null) line.words.add(w) else lines.add(Line(mutableListOf(w)))
        }
        return lines
    }

    private fun looksLikeTitle(line: Line, pageWidth: Int): Boolean {
        val text = line.text
        if (text.count { it.isLetter() } < 3) return false // page and bar numbers, "Bb", dynamics
        // Titles are centred, or at least run across the middle of the page
        val mid = (line.left + line.right) / 2f
        val crossesMiddle = line.left < pageWidth / 2 && line.right > pageWidth / 2
        if (!crossesMiddle && (mid < pageWidth * 0.3f || mid > pageWidth * 0.7f)) return false
        if (isNavigation(line)) return false
        val lower = text.lowercase()
        return NOT_TITLES.none { lower.startsWith(it) } && !COPYRIGHT.containsMatchIn(text)
    }

    /** An eBook's navigation bar or running header: mostly links ("Home", "Index") and page ranges ("1-299"). */
    private fun isNavigation(line: Line): Boolean {
        val tokens = line.words.flatMap { it.text.split('|') }.map { it.trim().lowercase() }.filter { it.isNotEmpty() }
        if (tokens.isEmpty()) return false
        val nav = tokens.count { it in NAV_WORDS || NAV_NUMBERS.matches(it) }
        val bars = line.words.count { '|' in it.text }
        return bars >= 2 || (nav >= 2 && nav * 2 >= tokens.size)
    }

    /** The song's name from a file name, or null when the name says nothing (IMG_1234, scan, a number). */
    fun fromFileName(raw: String?): String? {
        var name = raw?.substringAfterLast('/')?.trim() ?: return null
        name = name.replace(Regex("^\\d{10,}-"), "") // the time Incoming put in front of its copies
        name = name.replace(Regex("\\.[A-Za-z0-9]{1,5}$"), "") // .pdf, .Pdf, .jpg
        // "Rutter - Joseph's Carol" keeps its dash; other dashes and underscores join words
        val parts = name.split(Regex("\\s+[-–—]\\s+")).map(::words).toMutableList()
        // Voicings, "a cappella", "score" and the like said after the song's name
        while (parts.isNotEmpty()) {
            val last = parts.last()
            while (last.isNotEmpty() && isNoise(last.last(), last.getOrNull(last.size - 2))) {
                if (last.last().equals("cappella", true) && last.getOrNull(last.size - 2).equals("a", true)) last.removeAt(last.size - 1)
                last.removeAt(last.size - 1)
            }
            if (last.isEmpty()) parts.removeAt(parts.size - 1) else break
        }
        parts.firstOrNull()?.let { first -> while (first.isNotEmpty() && first.first().matches(Regex("\\d+"))) first.removeAt(0) }
        val result = clean(parts.filter { it.isNotEmpty() }.joinToString(" - ") { it.joinToString(" ") }) ?: return null
        if (GENERIC.matches(result) || result.count { it.isLetter() } < 3) return null
        return result
    }

    private fun words(part: String): MutableList<String> = part
        .replace(Regex("(?<=[a-z])(?=[A-Z])"), " ") // DoYouHear -> Do You Hear
        .replace(Regex("[_\\-+.]+"), " ").replace(Regex("[()\\[\\]{}]"), " ")
        .split(Regex("\\s+")).filter { it.isNotEmpty() }.toMutableList()

    private fun isNoise(word: String, before: String?): Boolean {
        val w = word.lowercase()
        if (w in NOISE) return true
        if (w.matches(Regex("v?\\d+"))) return true // versions, years, "final 2"
        if (w.matches(Regex("[satbm]{2,6}\\d?"))) return true // SATB, SSA, TTBB, SAATB
        return w == "cappella" && before?.lowercase() == "a"
    }

    /** Tidies the spacing, trailing punctuation and SHOUTING of a title. */
    fun clean(raw: String): String? {
        var t = raw.replace(Regex("\\s+"), " ").trim().trim(',', ';', ':', '-', '–', '—', '.', '*').trim()
        if (t.isEmpty()) return null
        val letters = t.filter { it.isLetter() }
        if (letters.length >= 3 && (letters.all { it.isUpperCase() } || letters.all { it.isLowerCase() })) t = titleCase(t)
        return t.take(MAX_LENGTH).trim()
    }

    private fun titleCase(t: String): String =
        t.lowercase().split(' ').mapIndexed { i, w ->
            if (i > 0 && w in SMALL_WORDS) w else w.replaceFirstChar { it.titlecase() }
        }.joinToString(" ")

    private const val TOP_PART = 0.4f
    private const val BIGGER_THAN_TEXT = 1.3f
    private const val MAX_LENGTH = 60
    private const val CAPS_BOOST = 1.15f

    private val NOT_TITLES = listOf(
        "words", "music", "text", "arr", "arranged", "composed", "lyrics", "for ", "from ", "edited", "ed.",
        "soprano", "alto", "tenor", "bass", "piano", "organ", "andante", "allegro", "adagio", "moderato", "largo",
        "lento", "presto", "maestoso", "tempo", "slowly", "gently", "with ", "dedicated", "commissioned", "written",
        "duration", "satb", "ssa", "ttbb", "a cappella", "unaccompanied",
    )
    private val NAV_WORDS = setOf(
        "home", "contents", "toc", "index", "indexes", "indices", "next", "previous", "prev", "back", "menu",
        "search", "bookmarks", "top", "<", ">", "«", "»", "◀", "▶",
    )
    /** A song number, maybe read run together with the title's first word ("242SING"). */
    private val SONG_NUMBER = Regex("(\\d{1,4})([A-Za-z][A-Za-z'’]*)?")
    private val NAV_NUMBERS =Regex("\\d+([-–—]\\d+)?") // page ranges and page numbers
    private val COPYRIGHT = Regex("©|\\(c\\)|copyright|all rights|printed in|www\\.|\\.com", RegexOption.IGNORE_CASE)
    private val NOISE = setOf(
        "acapella", "acappella", "accapella", "satb", "ssaa", "ttbb", "choir", "choral", "chorus",
        "score", "full", "vocal", "octavo", "sheet", "music", "pdf", "final", "draft", "copy", "new", "edit",
        "edited", "unaccompanied", "accompanied", "piano", "pno", "parts", "part", "arr", "arranged", "version",
        "mixed", "voices", "perusal", "sample", "preview", "web", "print", "lowres", "hires",
    )
    private val GENERIC = Regex(
        "(?i)(img|image|photo|pxl|dsc|scan|scanned|screenshot|document|doc|file|shared|untitled|download|page|cropped|camera|whatsapp)\\b.*",
    )
    private val SMALL_WORDS = setOf("a", "an", "and", "the", "of", "in", "on", "to", "for", "at", "by", "or", "with", "from")
}
