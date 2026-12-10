package com.cryptok.choirscanner.data

import org.junit.Assert.assertEquals
import org.junit.Test

class DisplayScaleTest {
    @Test
    fun smallImagesStayAsTheyAre() {
        assertEquals(1f, displayScale(1200, 1600, 1600, 12_000_000), 1e-6f)
    }

    @Test
    fun wideImagesShrinkToTheMaxWidth() {
        assertEquals(0.8f, displayScale(2000, 1500, 1600, 12_000_000), 1e-6f)
    }

    @Test
    fun tallJoinedSectionsShrinkToThePixelBudget() {
        // Ten pages joined: 2100 x 30000 would be 63 M pixels
        val s = displayScale(2100, 30000, 1600, 12_000_000)
        val pixels = (2100 * s) * (30000 * s)
        assertEquals(12_000_000f, pixels, 120_000f)
        assert(2100 * s <= 1600f)
    }
}
