package com.cryptok.choirscanner.ui

import android.graphics.Bitmap
import android.graphics.Paint
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import com.cryptok.choirscanner.data.Images
import com.cryptok.choirscanner.data.Layouts
import com.cryptok.choirscanner.data.StaffMap

/** One 5-line staff on the crop: a grand staff is split into its upper and lower half. */
private data class Line(val system: Int, val line: Int, val top: Float, val bottom: Float, val left: Float, val right: Float)

private fun lines(map: StaffMap): List<Line> = buildList {
    map.systems.forEachIndexed { s, row ->
        var l = 0
        for (r in row) {
            val h = (r.bottom - r.top) / r.lines
            for (i in 0 until r.lines) {
                add(Line(s, l, r.top + i * h, r.top + (i + 1) * h, r.left, r.right))
                l++
            }
        }
    }
}

private fun names(codes: List<String>): String =
    if (codes.isEmpty()) "Skip this staff" else codes.joinToString(" + ") { Layouts.name(it) }

/** Who sings on each staff: the staves found on the crop, labelled per line of music. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun StaffMapScreen(vm: AppViewModel) {
    val start = vm.staffMap ?: return
    var map by remember { mutableStateOf(start) }
    var part by remember { mutableStateOf(vm.myPart) }
    var editing by remember { mutableStateOf<Pair<Int, Int>?>(null) }
    val voices = map.voices
    val choices = Layouts.partChoices(voices)
    if (part != null && part !in choices) part = null

    Page("Who's on each staff?", onBack = vm::backToCrop) { mod ->
        Column(mod.fillMaxSize().verticalScroll(rememberScrollState(), flingBehavior = rememberQuickStopFling()).padding(16.dp)) {
            Text(
                "Each staff found is outlined. Tap a staff to change who sings or plays it (Pno for piano, Org for organ). " +
                    "A change also applies to the other lines of music with the same parts, unless you say otherwise.",
                style = MaterialTheme.typography.bodyMedium,
            )
            Spacer(Modifier.size(8.dp))
            StaffImage(vm.cropped, map, vm.cropWidth) { s, l -> editing = s to l }

            val presets = Layouts.presets.filter { map.systemsWithLines(it.staffCount) > 0 }
            if (presets.isNotEmpty()) {
                Spacer(Modifier.size(12.dp))
                Text("Quick fill", style = MaterialTheme.typography.titleSmall)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    presets.forEach { p -> AssistChip(onClick = { map = map.withPreset(p) }, label = { Text(p.label) }) }
                }
            }

            Spacer(Modifier.size(12.dp))
            map.labels.forEachIndexed { s, row ->
                Text("Line ${s + 1} of music · ${row.size} staves", style = MaterialTheme.typography.titleSmall)
                row.forEachIndexed { l, codes ->
                    Row(
                        Modifier.fillMaxWidth().clickable { editing = s to l }.padding(vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("Staff ${l + 1}", Modifier.padding(end = 12.dp), style = MaterialTheme.typography.bodyMedium)
                        Text(names(codes), style = MaterialTheme.typography.bodyLarge)
                    }
                }
                HorizontalDivider()
            }

            Spacer(Modifier.size(16.dp))
            Text("Which part is yours?", style = MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                // Picks, never toggles off: a second tap on your part (when the first seemed not to take)
                // used to clear it and save the section for all parts
                choices.forEach { v ->
                    FilterChip(selected = part == v, onClick = { part = v }, label = { Text(Layouts.name(v)) })
                }
                FilterChip(selected = part == null, onClick = { part = null }, label = { Text("Not sure yet") })
            }
            Text(
                "If your part splits (Tenor 1 and Tenor 2), you can pick which one after the music is read.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (vm.editing != null) {
                Spacer(Modifier.size(8.dp))
                Text(
                    "The music is read again with these labels. Notes you fixed by hand in this section will need fixing again. " +
                        "Nothing changes until you save.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Spacer(Modifier.size(20.dp))
            Button(
                onClick = { vm.confirmStaffMap(map, part) },
                enabled = voices.isNotEmpty(),
                modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp),
            ) { Text("Read the music") }
        }
    }

    editing?.let { (s, l) ->
        StaffDialog(map, s, l, onDismiss = { editing = null }) { codes, everywhere ->
            map = map.withLabel(s, l, codes, everywhere)
            editing = null
        }
    }
}

@Composable
private fun StaffImage(bitmap: Bitmap?, map: StaffMap, cropWidth: Int, onTap: (Int, Int) -> Unit) {
    if (bitmap == null) return
    // Staff boxes are in crop.png's pixels; the bitmap may be a smaller copy (long sections)
    val fullWidth = (if (cropWidth > 0) cropWidth else bitmap.width).toFloat()
    val small = remember(bitmap) { Images.forDisplay(bitmap).asImageBitmap() }
    val all = remember(map) { lines(map) }
    val color = MaterialTheme.colorScheme.primary
    val skipColor = MaterialTheme.colorScheme.outline
    val paint = remember {
        Paint().apply { isAntiAlias = true; typeface = Typeface.DEFAULT_BOLD }
    }
    Box(Modifier.fillMaxWidth()) {
        Image(small, contentDescription = "Highlighted section", modifier = Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
        Canvas(
            Modifier.matchParentSize().pointerInput(all) {
                detectTapGestures { p ->
                    val k = size.width / fullWidth
                    val x = p.x / k
                    val y = p.y / k
                    // The staff the tap is on, or the nearest one in height
                    all.filter { x >= it.left - 40 && x <= it.right + 40 }
                        .minByOrNull { if (y in it.top..it.bottom) 0f else minOf(kotlin.math.abs(y - it.top), kotlin.math.abs(y - it.bottom)) }
                        ?.let { onTap(it.system, it.line) }
                }
            },
        ) {
            val k = size.width / fullWidth
            paint.textSize = 14.dp.toPx()
            for (ln in all) {
                val codes = map.labels.getOrNull(ln.system)?.getOrNull(ln.line).orEmpty()
                val c = if (codes.isEmpty()) skipColor else color
                drawRect(
                    color = c,
                    topLeft = Offset(ln.left * k, ln.top * k),
                    size = Size((ln.right - ln.left) * k, (ln.bottom - ln.top) * k),
                    style = Stroke(width = 2.dp.toPx()),
                )
                val text = StaffMap.format(codes)
                paint.color = c.toArgb()
                val tw = paint.measureText(text)
                val x0 = ln.left * k + 4.dp.toPx()
                val y0 = ln.top * k + (ln.bottom - ln.top) * k / 2 + paint.textSize / 2
                paint.color = Color.White.copy(alpha = 0.85f).toArgb()
                drawContext.canvas.nativeCanvas.drawRect(x0 - 3.dp.toPx(), y0 - paint.textSize, x0 + tw + 3.dp.toPx(), y0 + 4.dp.toPx(), paint)
                paint.color = c.toArgb()
                drawContext.canvas.nativeCanvas.drawText(text, x0, y0, paint)
            }
        }
    }
}

private val QUICK = listOf("S", "A", "T", "B", "S A", "T B", "Solo", "S1", "S2", "A1", "A2", "T1", "T2", "B1", "B2", "Br", "Pno", "Org", "Ped", "-")

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StaffDialog(map: StaffMap, system: Int, line: Int, onDismiss: () -> Unit, onDone: (List<String>, Boolean) -> Unit) {
    var text by remember { mutableStateOf(StaffMap.format(map.labels[system][line])) }
    val others = map.othersLike(system)
    var everywhere by remember { mutableStateOf(true) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Line ${system + 1}, staff ${line + 1}") },
        text = {
            // Scrolls when the keyboard leaves too little room for the chips
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it },
                    label = { Text("Who's here, e.g. T B, Pno, or - to skip") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(names(StaffMap.parseCodes(text)), style = MaterialTheme.typography.bodySmall)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    (QUICK + map.customLabels.filter { it !in QUICK }).forEach { q -> AssistChip(onClick = { text = q }, label = { Text(q) }) }
                }
                if (others > 0) {
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { everywhere = !everywhere }) {
                        Checkbox(checked = everywhere, onCheckedChange = { everywhere = it })
                        Text("Same for the other $others line${if (others == 1) "" else "s"} with these parts")
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { onDone(StaffMap.parseCodes(text), everywhere && others > 0) }) { Text("Done") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
