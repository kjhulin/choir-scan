package com.cryptok.choirscanner.player

import com.cryptok.choirscanner.player.SnippetFrame.R
import com.cryptok.choirscanner.player.SnippetFrame.Transform
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SnippetFrameTest {
    private val eps = 0.01f

    @Test
    fun viewIsTheBarWhenFound() {
        val box = R(1356.8f, 1795.9f, 1740.2f, 2081.6f)
        val view = R(1449.2f, 1729.0f, 1750.2f, 1995.0f)
        assertEquals(view, SnippetFrame.target(box, view))
    }

    @Test
    fun withoutAViewTheBoxIsPaddedOnlyALittle() {
        // The old app padded 80% of the staff height either side and 260% below: on a closed
        // score (box = both staves) that showed several systems, too small to read on a phone.
        val box = R(100f, 1000f, 500f, 1300f)
        val t = SnippetFrame.target(box, null)
        assertTrue(t.w < box.w * 1.1f)
        assertTrue(t.h < box.h * 2f)
        assertTrue(t.x0 <= box.x0 && t.x1 >= box.x1 && t.y0 < box.y0 && t.y1 > box.y1)
    }

    @Test
    fun aViewAwayFromTheBarIsIgnored() {
        val box = R(100f, 1000f, 500f, 1300f)
        val off = R(900f, 1000f, 1200f, 1300f)
        assertEquals(SnippetFrame.target(box, null), SnippetFrame.target(box, off))
    }

    @Test
    fun contextReachesTheBarsEitherSide() {
        val c = SnippetFrame.context(R(400f, 200f, 700f, 500f))
        assertEquals(175f, c.x0, eps)
        assertEquals(925f, c.x1, eps)
        assertEquals(50f, c.y0, eps)
        assertEquals(650f, c.y1, eps)
    }

    @Test
    fun fitFillsTheFrameWithTheBarCentred() {
        val target = R(225f, 150f, 525f, 450f) // 300 x 300
        val t = SnippetFrame.fit(target, 900f, 600f)
        assertEquals(2f, t.scale, eps)
        // The bar's middle lands in the frame's middle
        assertEquals(450f, target.cx * t.scale + t.dx, eps)
        assertEquals(300f, target.cy * t.scale + t.dy, eps)
    }

    @Test
    fun zoomKeepsThePointUnderTheFingers() {
        val t = Transform(2f, -100f, -50f)
        val g = SnippetFrame.gesture(t, 1.5f, 300f, 200f, 0f, 0f, 2000f, 2000f, 900f, 600f, 0.1f, 10f)
        assertEquals(3f, g.scale, eps)
        // Image point under (300, 200) before the zoom is still there
        val ix = (300f - t.dx) / t.scale
        val iy = (200f - t.dy) / t.scale
        assertEquals(300f, ix * g.scale + g.dx, eps)
        assertEquals(200f, iy * g.scale + g.dy, eps)
    }

    @Test
    fun zoomStaysInItsLimits() {
        val t = Transform(2f, 0f, 0f)
        assertEquals(10f, SnippetFrame.gesture(t, 100f, 0f, 0f, 0f, 0f, 2000f, 2000f, 900f, 600f, 0.5f, 10f).scale, eps)
        assertEquals(0.5f, SnippetFrame.gesture(t, 0.01f, 0f, 0f, 0f, 0f, 2000f, 2000f, 900f, 600f, 0.5f, 10f).scale, eps)
    }

    @Test
    fun panStopsAtTheEdgesAndSmallImagesAreCentred() {
        // 1000 x 200 image at scale 1 in a 900 x 600 frame: x can move 100 px, y is centred
        val c = SnippetFrame.clamp(Transform(1f, 50f, -300f), 1000f, 200f, 900f, 600f)
        assertEquals(0f, c.dx, eps)
        assertEquals(200f, c.dy, eps)
        val d = SnippetFrame.clamp(Transform(1f, -500f, 0f), 1000f, 200f, 900f, 600f)
        assertEquals(-100f, d.dx, eps)
    }

    @Test
    fun minAndMaxZoom() {
        assertEquals(0.5f, SnippetFrame.minScale(1800f, 600f, 900f, 600f, 2f), eps)
        assertEquals(0.4f, SnippetFrame.minScale(100f, 100f, 900f, 600f, 0.4f), eps)
        assertEquals(10f, SnippetFrame.maxScale(2f), eps)
        assertEquals(3f, SnippetFrame.maxScale(0.3f), eps)
    }
}
