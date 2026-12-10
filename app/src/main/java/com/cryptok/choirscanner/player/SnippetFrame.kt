package com.cryptok.choirscanner.player

/**
 * Where the Check bars screen looks on the page, and how it zooms there.
 *
 * Two rectangles in crop.png pixels: [target], the bar being checked (barline to barline on the
 * singer's staff, with its lyrics), which fills the frame at first; and [context], a bit more of
 * the page around it, cut from the image too so the user can pinch out or drag to the bars
 * either side. Pure Kotlin (no Android types) so it can be unit tested.
 */
object SnippetFrame {
    data class R(val x0: Float, val y0: Float, val x1: Float, val y1: Float) {
        val w get() = x1 - x0
        val h get() = y1 - y0
        val cx get() = (x0 + x1) / 2
        val cy get() = (y0 + y1) / 2
        fun offset(dx: Float, dy: Float) = R(x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        fun scaled(s: Float) = R(x0 * s, y0 * s, x1 * s, y1 * s)
        fun clampTo(w: Float, h: Float) = R(x0.coerceIn(0f, w), y0.coerceIn(0f, h), x1.coerceIn(0f, w), y1.coerceIn(0f, h))
    }

    /** How far past the bar the cut-out reaches, as a share of the bar's width / height. */
    const val CONTEXT_X = 0.75f
    const val CONTEXT_Y = 0.5f

    /**
     * The bar to show. [view] is choirscan/snippet.py's barline-to-barline view when the reader
     * found the staff; else [box] is used, which runs between the notes of the bars either side
     * and spans the staff (or, on a closed score, both staves of the system), so it is padded a
     * little, more below for the lyrics. A view that doesn't reach the box is ignored.
     */
    fun target(box: R, view: R?): R {
        if (view != null && view.w > 1 && view.h > 1 && view.x1 > box.x0 && view.x0 < box.x1) return view
        val padX = box.w * 0.04f
        return R(box.x0 - padX, box.y0 - box.h * 0.25f, box.x1 + padX, box.y1 + box.h * 0.6f)
    }

    /** The part of the page to cut out around [target]: the bars either side and a little above and below. */
    fun context(target: R): R =
        R(
            target.x0 - target.w * CONTEXT_X, target.y0 - target.h * CONTEXT_Y,
            target.x1 + target.w * CONTEXT_X, target.y1 + target.h * CONTEXT_Y,
        )

    /** How the image is drawn: screen = image * [scale] + ([dx], [dy]). */
    data class Transform(val scale: Float, val dx: Float, val dy: Float)

    /** [target] (in image pixels) as big as fits in a [vw] x [vh] frame, centred. */
    fun fit(target: R, vw: Float, vh: Float): Transform {
        val s = minOf(vw / target.w.coerceAtLeast(1f), vh / target.h.coerceAtLeast(1f))
        return Transform(s, vw / 2 - target.cx * s, vh / 2 - target.cy * s)
    }

    /** Smallest zoom: the whole cut-out in the frame (never more than the bar's own fit). */
    fun minScale(iw: Float, ih: Float, vw: Float, vh: Float, fitScale: Float): Float =
        minOf(minOf(vw / iw.coerceAtLeast(1f), vh / ih.coerceAtLeast(1f)), fitScale)

    /** Biggest zoom: 5 times the bar's fit, at least 3 screen pixels per image pixel. */
    fun maxScale(fitScale: Float): Float = maxOf(fitScale * 5f, 3f)

    /**
     * Zooms by [zoom] about the screen point ([px], [py]) and moves by ([panX], [panY]), keeping the
     * zoom in [min]..[max] and the image over the frame (centred along a side where it's smaller).
     */
    fun gesture(
        t: Transform, zoom: Float, px: Float, py: Float, panX: Float, panY: Float,
        iw: Float, ih: Float, vw: Float, vh: Float, min: Float, max: Float,
    ): Transform {
        val s = (t.scale * zoom).coerceIn(min, max)
        val k = s / t.scale
        return clamp(Transform(s, px - (px - t.dx) * k + panX, py - (py - t.dy) * k + panY), iw, ih, vw, vh)
    }

    fun clamp(t: Transform, iw: Float, ih: Float, vw: Float, vh: Float): Transform {
        fun axis(d: Float, size: Float, view: Float): Float =
            if (size <= view) (view - size) / 2 else d.coerceIn(view - size, 0f)
        return Transform(t.scale, axis(t.dx, iw * t.scale, vw), axis(t.dy, ih * t.scale, vh))
    }
}
