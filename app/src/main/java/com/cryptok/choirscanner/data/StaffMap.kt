package com.cryptok.choirscanner.data

/** One staff (or grand staff, [lines] = 2) found on the crop, in its pixels. */
data class StaffRect(val top: Float, val bottom: Float, val left: Float, val right: Float, val lines: Int)

/**
 * Who sings or plays on every 5-line staff of every system of the highlighted section.
 * [labels][system][line] holds voice codes (["T", "B"] for a shared staff, ["PnoR"] for a
 * piano's right hand, [] to skip a staff).
 * Systems can differ: a solo staff can join, or tenors and basses can share a staff in one
 * system and have two in the next.
 */
data class StaffMap(val systems: List<List<StaffRect>>, val labels: List<List<List<String>>>) {

    /**
     * Changes one staff. With [everywhere], also the same staff of every other system that had
     * exactly the same parts as this one (same staves, same labels): two systems with as many
     * staves can still hold different parts (two alto lines in one, alto and solo in the next).
     * "Pno" or "Org" labels a whole keyboard: both staves of a grand staff get their hands
     * (PnoR, PnoL), and a single staff under an organ's grand staff becomes its pedals.
     */
    fun withLabel(system: Int, line: Int, codes: List<String>, everywhere: Boolean): StaffMap {
        val changes = keyboardLabels(system, line, codes)
        return copy(
            labels = labels.mapIndexed { s, row ->
                if (s == system || (everywhere && sameParts(s, system))) {
                    row.mapIndexed { l, old -> changes[l] ?: old }
                } else row
            },
        )
    }

    /** The staves of [system] to change, by line, for [codes] put on [line]. */
    private fun keyboardLabels(system: Int, line: Int, codes: List<String>): Map<Int, List<String>> {
        val kb = codes.firstOrNull { it == "Pno" || it == "Org" } ?: return mapOf(line to codes)
        // Which staff object the line is in, and where in it
        var first = 0
        val rects = systems.getOrNull(system).orEmpty()
        for ((i, r) in rects.withIndex()) {
            if (line < first + r.lines) {
                return if (r.lines >= 2) {
                    mapOf(first to listOf(kb + "R"), first + 1 to listOf(kb + "L"))
                } else {
                    val underGrand = i > 0 && rects[i - 1].lines >= 2
                    mapOf(line to listOf(if (kb == "Org" && underGrand) "Ped" else kb + "R"))
                }
            }
            first += r.lines
        }
        return mapOf(line to listOf(kb + "R"))
    }

    /** Applies a preset to every system that has as many staves as it does. */
    fun withPreset(layout: StaffLayout): StaffMap = copy(
        labels = labels.map { row -> if (row.size == layout.staffCount) layout.staves.map { it.toList() } else row },
    )

    /** Labels the user typed that aren't standard codes ("Upright bass"), to offer on every staff. */
    val customLabels: List<String>
        get() = labels.flatten().flatten().distinct().filter { standardCode(it) == null }

    fun systemsWithLines(n: Int): Int = labels.count { it.size == n }

    /** Whether systems [a] and [b] hold the same parts on the same kind of staves. */
    fun sameParts(a: Int, b: Int): Boolean =
        labels[a] == labels[b] && systems.getOrNull(a)?.map { it.lines } == systems.getOrNull(b)?.map { it.lines }

    /** How many other systems hold the same parts as [system]. */
    fun othersLike(system: Int): Int = labels.indices.count { it != system && sameParts(it, system) }

    /** Every voice, top to bottom in the order they first appear. */
    val voices: List<String>
        get() {
            val out = ArrayList<String>()
            for (row in labels) {
                var prev = -1
                for (code in row.flatten()) {
                    val i = out.indexOf(code)
                    if (i >= 0) prev = i else { out.add(prev + 1, code); prev++ }
                }
            }
            return out
        }

    /** The layout of the most common kind of system, to remember for next time. */
    val mostCommon: List<List<String>>
        get() = labels.groupingBy { it }.eachCount().maxByOrNull { it.value }?.key ?: emptyList()

    val label: String
        get() {
            val kinds = labels.distinct()
            val main = mostCommon.joinToString(" / ") { if (it.isEmpty()) "-" else it.joinToString(" ") }
            return if (kinds.size > 1) "$main (changes)" else main
        }

    companion object {
        /**
         * "T B", "T,B" -> [T, B]; "piano" -> [Pno]; "-" or blank -> [] (skip the staff). Text
         * that isn't all voice codes is one part of its own: "Upright bass" -> [Upright bass].
         */
        fun parseCodes(text: String): List<String> {
            val tokens = text.split(' ', ',', '/').map { it.trim() }.filter { it.isNotEmpty() && it != "-" }
            val codes = tokens.map { standardCode(it) }
            if (codes.all { it != null }) return codes.filterNotNull().take(4)
            val name = text.trim().replace(Regex("\\s+"), " ")
            return if (name.isEmpty() || name == "-") emptyList() else listOf(name)
        }

        /** A voice or keyboard code in its usual spelling ("t2" -> T2, "piano" -> Pno), else null. */
        fun standardCode(token: String): String? {
            val t = token.lowercase()
            KEYBOARD_WORDS[t]?.let { return it }
            if (t == "solo") return "Solo"
            if (t == "bar") return "Br"
            val m = Regex("(s|a|t|b|br)(\\d[a-c]?)?").matchEntire(t) ?: return null
            val voice = if (m.groupValues[1] == "br") "Br" else m.groupValues[1].uppercase()
            return voice + m.groupValues[2]
        }

        private val KEYBOARD_WORDS = mapOf(
            "pno" to "Pno", "piano" to "Pno", "org" to "Org", "organ" to "Org", "ped" to "Ped", "pedal" to "Ped", "pedals" to "Ped",
            "pnor" to "PnoR", "pnol" to "PnoL", "orgr" to "OrgR", "orgl" to "OrgL",
        )

        fun format(codes: List<String>): String = if (codes.isEmpty()) "-" else codes.joinToString(" ")
    }
}
