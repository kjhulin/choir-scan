package com.cryptok.choirscanner.data

import org.junit.Assert.assertEquals
import org.junit.Test

class StaffMapTest {
    private fun rects(n: Int) = List(n) { StaffRect(0f, 0f, 0f, 0f, 1) }
    private val satb = listOf(listOf("S"), listOf("A"), listOf("T"), listOf("B"))
    private val map = StaffMap(
        listOf(rects(4), rects(5), rects(3), rects(4)),
        listOf(satb, listOf(listOf("Solo")) + satb, listOf(listOf("S"), listOf("A"), listOf("T", "B")), satb),
    )

    @Test fun voicesInOrder() {
        assertEquals(listOf("Solo", "S", "A", "T", "B"), map.voices)
    }

    @Test fun editCarriesToSystemsWithTheSameStaves() {
        val m = map.withLabel(0, 3, listOf("B1", "B2"), everywhere = true)
        assertEquals(listOf("B1", "B2"), m.labels[0][3])
        assertEquals(listOf("B1", "B2"), m.labels[3][3])
        assertEquals(listOf("T"), m.labels[1][3]) // 5-staff system untouched
        val one = map.withLabel(0, 3, listOf("Br"), everywhere = false)
        assertEquals(listOf("B"), one.labels[3][3])
    }

    @Test fun editSkipsSystemsWithOtherPartsOnAsManyStaves() {
        val a2 = listOf(listOf("S"), listOf("A1"), listOf("A2"), listOf("T"), listOf("B"))
        val solo = listOf(listOf("Solo")) + satb
        val m0 = StaffMap(List(3) { rects(5) }, listOf(a2, solo, a2))
        assertEquals(1, m0.othersLike(0))
        val m = m0.withLabel(0, 4, listOf("Br"), everywhere = true)
        assertEquals(listOf("Br"), m.labels[2][4])
        assertEquals(listOf("B"), m.labels[1][4]) // the solo system keeps its basses
    }

    @Test fun presetsAndLabel() {
        val m = map.withPreset(Layouts.presets.first { it.id == "satb2" })
        assertEquals(map.labels, m.labels) // no 2-staff systems
        assertEquals(satb, map.mostCommon)
        assertEquals("S / A / T / B (changes)", map.label)
        assertEquals(listOf("T", "B"), StaffMap.parseCodes(" T, B "))
        assertEquals(emptyList<String>(), StaffMap.parseCodes("-"))
        assertEquals(listOf("Pno"), StaffMap.parseCodes("piano"))
        assertEquals(listOf("T1", "Br"), StaffMap.parseCodes("t1 br"))
        assertEquals(listOf("Upright bass"), StaffMap.parseCodes(" Upright  bass "))
        val map = StaffMap(
            listOf(listOf(StaffRect(0f, 1f, 0f, 1f, 1), StaffRect(2f, 3f, 0f, 1f, 1))),
            listOf(listOf(listOf("S"), listOf("Upright bass"))),
        )
        assertEquals(listOf("Upright bass"), map.customLabels)
    }

    @Test fun keyboardLabelsBothStavesOfAGrandStaff() {
        val one = StaffRect(0f, 0f, 0f, 0f, 1)
        val grand = StaffRect(0f, 0f, 0f, 0f, 2)
        val m = StaffMap(
            listOf(listOf(one, one, grand, one)),
            listOf(listOf(listOf("S", "A"), listOf("T", "B"), emptyList(), emptyList(), emptyList())),
        )
        val pno = m.withLabel(0, 3, listOf("Pno"), everywhere = false)
        assertEquals(listOf(listOf("PnoR"), listOf("PnoL")), pno.labels[0].subList(2, 4))
        val org = m.withLabel(0, 2, listOf("Org"), everywhere = false).withLabel(0, 4, listOf("Org"), everywhere = false)
        assertEquals(listOf(listOf("OrgR"), listOf("OrgL"), listOf("Ped")), org.labels[0].subList(2, 5))
        assertEquals(listOf("S", "A", "T", "B", "OrgR", "OrgL", "Ped"), org.voices)
    }
}
