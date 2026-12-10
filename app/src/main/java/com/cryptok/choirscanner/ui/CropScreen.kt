package com.cryptok.choirscanner.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.cryptok.choirscanner.data.Images
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

private sealed interface DragMode {
    data class Corner(val index: Int) : DragMode // 0 TL, 1 TR, 2 BR, 3 BL
    data class Edge(val index: Int) : DragMode // 0 top, 1 right, 2 bottom, 3 left
    data class Move(val start: Rect, val grab: Offset) : DragMode
    data class New(val anchor: Offset) : DragMode
}

/**
 * Highlight the section to practice: drag the corners or edges, drag inside to move,
 * or drag outside to draw a new box. The selection is kept as fractions of the page.
 */
@Composable
fun CropScreen(vm: AppViewModel) {
    val page = vm.page
    if (page == null) {
        LaunchedEffect(Unit) { vm.home() }
        return
    }
    val preview = remember(page) { Images.preview(page, 2048) }
    val image = remember(preview) { preview.asImageBitmap() }
    var sel by remember { mutableStateOf(Rect(0.04f, 0.04f, 0.96f, 0.45f)) }
    val touch = with(LocalDensity.current) { 32.dp.toPx() }

    val before = vm.pagesBefore
    val pdfPage = vm.source?.pdfPage
    val title = when {
        before > 0 -> "Page ${before + 1} of the section"
        MAX_BARS > 0 -> "Highlight up to $MAX_BARS bars"
        else -> "Highlight the section"
    }
    Page(
        title,
        onBack = vm::backFromCrop,
        actions = {
            if (pdfPage != null) TextButton(onClick = vm::choosePdfPage) { Text("Page ${pdfPage + 1} ▾") }
        },
    ) { mod ->
        Column(mod.fillMaxSize()) {
            Text(
                if (before > 0) {
                    "Highlight where the section goes on, from the top line of music. It's joined to the ${if (before == 1) "page" else "$before pages"} before."
                } else {
                    "Include whole lines of music, from the clefs at the left, with every voice and the words under them. You'll pick the exact bars after reading. If the section goes on over the page, use Next page."
                },
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
            BoxWithConstraints(Modifier.weight(1f).fillMaxWidth().padding(8.dp)) {
                val w = constraints.maxWidth.toFloat()
                val h = constraints.maxHeight.toFloat()
                val scale = min(w / image.width, h / image.height)
                val dw = image.width * scale
                val dh = image.height * scale
                val ox = (w - dw) / 2
                val oy = (h - dh) / 2

                fun toScreen(r: Rect) = Rect(ox + r.left * dw, oy + r.top * dh, ox + r.right * dw, oy + r.bottom * dh)
                fun toNorm(p: Offset) = Offset(((p.x - ox) / dw).coerceIn(0f, 1f), ((p.y - oy) / dh).coerceIn(0f, 1f))

                Canvas(
                    Modifier.fillMaxSize().pointerInput(dw, dh) {
                        var mode: DragMode? = null
                        detectDragGestures(
                            onDragStart = { p ->
                                val s = toScreen(sel)
                                val corners = listOf(s.topLeft, s.topRight, s.bottomRight, s.bottomLeft)
                                val c = corners.indexOfFirst { (it - p).getDistance() < touch }
                                mode = when {
                                    c >= 0 -> DragMode.Corner(c)
                                    abs(p.y - s.top) < touch / 2 && p.x in s.left..s.right -> DragMode.Edge(0)
                                    abs(p.x - s.right) < touch / 2 && p.y in s.top..s.bottom -> DragMode.Edge(1)
                                    abs(p.y - s.bottom) < touch / 2 && p.x in s.left..s.right -> DragMode.Edge(2)
                                    abs(p.x - s.left) < touch / 2 && p.y in s.top..s.bottom -> DragMode.Edge(3)
                                    s.contains(p) -> DragMode.Move(sel, toNorm(p))
                                    else -> DragMode.New(toNorm(p))
                                }
                            },
                            onDrag = { change, _ ->
                                change.consume()
                                val n = toNorm(change.position)
                                val minW = 0.05f
                                sel = when (val m = mode) {
                                    is DragMode.Corner -> when (m.index) {
                                        0 -> Rect(min(n.x, sel.right - minW), min(n.y, sel.bottom - minW), sel.right, sel.bottom)
                                        1 -> Rect(sel.left, min(n.y, sel.bottom - minW), max(n.x, sel.left + minW), sel.bottom)
                                        2 -> Rect(sel.left, sel.top, max(n.x, sel.left + minW), max(n.y, sel.top + minW))
                                        else -> Rect(min(n.x, sel.right - minW), sel.top, sel.right, max(n.y, sel.top + minW))
                                    }
                                    is DragMode.Edge -> when (m.index) {
                                        0 -> sel.copy(top = min(n.y, sel.bottom - minW))
                                        1 -> sel.copy(right = max(n.x, sel.left + minW))
                                        2 -> sel.copy(bottom = max(n.y, sel.top + minW))
                                        else -> sel.copy(left = min(n.x, sel.right - minW))
                                    }
                                    is DragMode.Move -> {
                                        val dx = (n.x - m.grab.x).coerceIn(-m.start.left, 1f - m.start.right)
                                        val dy = (n.y - m.grab.y).coerceIn(-m.start.top, 1f - m.start.bottom)
                                        m.start.translate(dx, dy)
                                    }
                                    is DragMode.New -> Rect(
                                        min(m.anchor.x, n.x), min(m.anchor.y, n.y),
                                        max(max(m.anchor.x, n.x), min(m.anchor.x, n.x) + minW),
                                        max(max(m.anchor.y, n.y), min(m.anchor.y, n.y) + minW),
                                    )
                                    null -> sel
                                }
                            },
                            onDragEnd = { mode = null },
                        )
                    },
                ) {
                    drawImage(
                        image,
                        dstOffset = IntOffset(ox.roundToInt(), oy.roundToInt()),
                        dstSize = IntSize(dw.roundToInt(), dh.roundToInt()),
                    )
                    val s = toScreen(sel)
                    val dim = Color.Black.copy(alpha = 0.45f)
                    drawRect(dim, Offset(ox, oy), Size(dw, s.top - oy))
                    drawRect(dim, Offset(ox, s.bottom), Size(dw, oy + dh - s.bottom))
                    drawRect(dim, Offset(ox, s.top), Size(s.left - ox, s.height))
                    drawRect(dim, Offset(s.right, s.top), Size(ox + dw - s.right, s.height))
                    val accent = Color(0xFF2196F3)
                    drawRect(accent, s.topLeft, s.size, style = Stroke(width = 3.dp.toPx()))
                    listOf(s.topLeft, s.topRight, s.bottomRight, s.bottomLeft).forEach {
                        drawCircle(Color.White, 10.dp.toPx(), it)
                        drawCircle(accent, 7.dp.toPx(), it)
                    }
                }
            }
            // Pad a little so clefs and lyrics at the edge aren't cut off
            fun chosen(): android.graphics.Rect {
                val pad = 0.01f
                return android.graphics.Rect(
                    ((sel.left - pad).coerceAtLeast(0f) * page.width).roundToInt(),
                    ((sel.top - pad).coerceAtLeast(0f) * page.height).roundToInt(),
                    ((sel.right + pad).coerceAtMost(1f) * page.width).roundToInt(),
                    ((sel.bottom + pad).coerceAtMost(1f) * page.height).roundToInt(),
                )
            }
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    OutlinedButton(onClick = { sel = Rect(0f, 0f, 1f, 1f) }, modifier = Modifier.weight(1f)) { Text("Whole page") }
                    OutlinedButton(onClick = { vm.addPage(chosen()) }, modifier = Modifier.weight(1f)) { Text("Next page +") }
                }
                Button(
                    onClick = { vm.setCrop(chosen()) },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                ) { Text(if (before > 0) "Done, read ${before + 1} pages" else "Use this section") }
            }
        }
    }
}
