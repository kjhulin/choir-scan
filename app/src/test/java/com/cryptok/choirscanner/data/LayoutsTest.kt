package com.cryptok.choirscanner.data

import org.junit.Assert.assertEquals
import org.junit.Test

class LayoutsTest {
    @Test
    fun namesSplitParts() {
        assertEquals("Tenor", Layouts.name("T"))
        assertEquals("Soprano 3", Layouts.name("S3"))
        assertEquals("Tenor 1b", Layouts.name("T1b"))
        assertEquals("Baritone 2", Layouts.name("Br2"))
        assertEquals("Solo", Layouts.name("Solo"))
    }

    @Test
    fun findsMyPartAfterASplit() {
        val voices = listOf("Soprano", "Alto", "Tenor 1", "Tenor 2", "Bass")
        assertEquals(2, Layouts.myVoiceIndex("T", voices))
        assertEquals(3, Layouts.myVoiceIndex("T2", voices))
        assertEquals(4, Layouts.myVoiceIndex("B", voices))
        assertEquals(-1, Layouts.myVoiceIndex(null, voices))
        // "Tenor" must not match "Tenor 1" when an exact Tenor exists
        assertEquals(0, Layouts.myVoiceIndex("T", listOf("Tenor", "Tenor 1")))
    }

    @Test
    fun keyboardParts() {
        assertEquals("Piano right hand", Layouts.name("PnoR"))
        assertEquals("Organ pedals", Layouts.name("Ped"))
        assertEquals(listOf("S", "A", "Pno", "PnoR", "PnoL"), Layouts.partChoices(listOf("S", "A", "PnoR", "PnoL")))
        val voices = listOf("Soprano", "Alto", "Organ right hand", "Organ left hand", "Organ pedals")
        assertEquals(listOf(2, 3, 4), Layouts.myVoiceIndices("Org", voices))
        assertEquals(2, Layouts.myVoiceIndex("Org", voices))
        assertEquals(listOf(3), Layouts.myVoiceIndices("OrgL", voices))
        // A split voice still picks only its first sub-part
        assertEquals(listOf(0), Layouts.myVoiceIndices("T", listOf("Tenor 1", "Tenor 2")))
    }

    @Test
    fun partCodesFromNames() {
        assertEquals("T2", Layouts.codeFor("Tenor 2"))
        assertEquals("S", Layouts.codeFor("Soprano"))
        assertEquals("T1b", Layouts.codeFor("Tenor 1b"))
        assertEquals("PnoR", Layouts.codeFor("Piano right hand"))
        assertEquals("Solo", Layouts.codeFor("Solo"))
        for (c in listOf("S", "A", "Br2", "T1a", "Ped", "Solo")) assertEquals(c, Layouts.codeFor(Layouts.name(c)))
    }

    @Test
    fun playerOffersEveryVoiceAndWholeKeyboards() {
        val voices = listOf("Soprano", "Alto", "Tenor 1", "Tenor 2", "Bass", "Piano right hand", "Piano left hand")
        val choices = Layouts.playerChoices(voices)
        assertEquals(listOf("S", "A", "T1", "T2", "B", "Pno", "PnoR", "PnoL"), choices)
        // Each choice finds its voice(s) again
        assertEquals(listOf(3), Layouts.myVoiceIndices("T2", voices))
        assertEquals(listOf(5, 6), Layouts.myVoiceIndices("Pno", voices))
    }
}
