package com.cryptok.choirscanner.data

/**
 * How the parts sit on the staves of one system, top to bottom. An empty staff is skipped.
 * Keyboard staves use PnoR/PnoL (piano hands), OrgR/OrgL and Ped (organ).
 */
data class StaffLayout(val id: String, val label: String, val detail: String, val staves: List<List<String>>) {
    val voices: List<String> get() = staves.flatten()
    val staffCount: Int get() = staves.size
}

object Layouts {
    val presets = listOf(
        StaffLayout("satb4", "SATB, 4 staves", "One staff per voice (open score)", listOf(listOf("S"), listOf("A"), listOf("T"), listOf("B"))),
        StaffLayout("satb2", "SA / TB, 2 staves", "Sopranos and altos share the top staff, tenors and basses the bottom (hymn style)", listOf(listOf("S", "A"), listOf("T", "B"))),
        StaffLayout("satb4p", "SATB, 4 staves + piano", "Open score with the piano part underneath", listOf(listOf("S"), listOf("A"), listOf("T"), listOf("B"), listOf("PnoR"), listOf("PnoL"))),
        StaffLayout("satb2p", "SA / TB, 2 staves + piano", "Shared staves with the piano part underneath", listOf(listOf("S", "A"), listOf("T", "B"), listOf("PnoR"), listOf("PnoL"))),
        StaffLayout("satb2o", "SA / TB + organ", "Shared staves with organ manuals and pedals underneath", listOf(listOf("S", "A"), listOf("T", "B"), listOf("OrgR"), listOf("OrgL"), listOf("Ped"))),
        StaffLayout("ssa", "SSA, 3 staves", "Soprano 1, Soprano 2, Alto", listOf(listOf("S1"), listOf("S2"), listOf("A"))),
        StaffLayout("sab", "SAB, 3 staves", "Soprano, Alto, Baritone", listOf(listOf("S"), listOf("A"), listOf("Br"))),
        StaffLayout("ttbb", "TTBB, 2 staves", "Tenors share the top staff, basses the bottom", listOf(listOf("T1", "T2"), listOf("B1", "B2"))),
        StaffLayout("unison", "One line", "A single melody line", listOf(listOf("S"))),
        StaffLayout("melpno", "Melody + piano", "A sung line over a piano part (song sheet)", listOf(listOf("S"), listOf("PnoR"), listOf("PnoL"))),
        StaffLayout("piano", "Piano", "Piano alone, both hands", listOf(listOf("PnoR"), listOf("PnoL"))),
        StaffLayout("organ", "Organ", "Organ manuals and pedals", listOf(listOf("OrgR"), listOf("OrgL"), listOf("Ped"))),
    )

    val names = mapOf(
        "S" to "Soprano", "A" to "Alto", "T" to "Tenor", "B" to "Bass", "Br" to "Baritone",
        "Pno" to "Piano", "PnoR" to "Piano right hand", "PnoL" to "Piano left hand",
        "Org" to "Organ", "OrgR" to "Organ right hand", "OrgL" to "Organ left hand", "Ped" to "Organ pedals",
    )

    /** Staff codes played on a keyboard: kept whole (chords, inner voices), never split into singers. */
    val keyboardStaves = setOf("PnoR", "PnoL", "OrgR", "OrgL", "Ped")

    fun isKeyboard(code: String) = code in keyboardStaves || code == "Pno" || code == "Org"

    /** Pno for PnoR/PnoL, Org for OrgR/OrgL/Ped, else null. */
    fun keyboardOf(code: String): String? = when (code) {
        "PnoR", "PnoL", "Pno" -> "Pno"
        "OrgR", "OrgL", "Ped", "Org" -> "Org"
        else -> null
    }

    /**
     * The parts to offer as "my part": every voice, and for a keyboard, "both hands"
     * (Pno or Org) ahead of its separate hands.
     */
    fun partChoices(codes: List<String>): List<String> = buildList {
        for (c in codes) {
            val kb = keyboardOf(c)
            if (kb != null && kb !in this) add(kb)
            if (c !in this) add(c)
        }
    }

    /**
     * Soprano for S, Soprano 3 for S3, Tenor 1b for T1b. Recognition splits a one-voice staff
     * into numbered sub-parts where its music divides (T into T1, T2; T1 into T1a, T1b).
     */
    fun name(code: String): String {
        names[code]?.let { return it }
        val m = Regex("(S|A|T|B|Br)(\\d[a-c]?)").matchEntire(code) ?: return code
        return names.getValue(m.groupValues[1]) + " " + m.groupValues[2]
    }

    /**
     * The code of a part from its name, the reverse of [name]: T2 for Tenor 2, PnoR for Piano right
     * hand. A name with no code (Solo, a custom label) is its own code, which [name] gives back as is.
     */
    fun codeFor(voiceName: String): String {
        names.entries.firstOrNull { it.value == voiceName }?.let { return it.key }
        val m = Regex("(Soprano|Alto|Tenor|Bass|Baritone) (\\d[a-c]?)").matchEntire(voiceName) ?: return voiceName
        return names.entries.first { it.value == m.groupValues[1] }.key + m.groupValues[2]
    }

    /**
     * The parts a singer can pick in the player, as codes for [myVoiceIndices]: one per recognized
     * voice, and a whole keyboard (both hands) ahead of its hands.
     */
    fun playerChoices(voiceNames: List<String>): List<String> = partChoices(voiceNames.map(::codeFor))

    /**
     * The voice that is "my part" among the recognized [voiceNames]: an exact match, or
     * else the first sub-part of a voice that split (Tenor 1 when my part is Tenor).
     */
    fun myVoiceIndex(myPart: String?, voiceNames: List<String>): Int = myVoiceIndices(myPart, voiceNames).firstOrNull() ?: -1

    /**
     * Every voice that is "my part": as [myVoiceIndex], except that a whole keyboard
     * (Piano, Organ) is all of its hands and pedals.
     */
    fun myVoiceIndices(myPart: String?, voiceNames: List<String>): List<Int> {
        if (myPart == null) return emptyList()
        val mine = name(myPart)
        val exact = voiceNames.indexOf(mine)
        if (exact >= 0) return listOf(exact)
        val prefixed = voiceNames.indices.filter { voiceNames[it].startsWith("$mine ") }
        return if (myPart == "Pno" || myPart == "Org") prefixed else prefixed.take(1)
    }

    /**
     * Parses a custom layout like "S A / T B / - / -": staves separated by "/",
     * voices by spaces or commas, "-" for a staff to ignore.
     */
    fun parseCustom(text: String): StaffLayout? {
        val staves = text.split("/").map { staff ->
            staff.split(' ', ',').map { it.trim() }.filter { it.isNotEmpty() && it != "-" }
        }
        if (staves.isEmpty() || staves.all { it.isEmpty() } || staves.size > 8) return null
        if (staves.any { it.size > 4 }) return null
        return StaffLayout("custom", "Custom", text.trim(), staves)
    }

    fun byId(id: String?): StaffLayout? = presets.firstOrNull { it.id == id }
}
