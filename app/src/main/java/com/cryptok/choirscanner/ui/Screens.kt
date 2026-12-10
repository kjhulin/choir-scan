package com.cryptok.choirscanner.ui

import android.app.Activity
import android.os.Handler
import android.os.Looper
import android.content.Intent
import android.graphics.Bitmap
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.Canvas
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.CameraAlt
import androidx.compose.material.icons.filled.Checklist
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.FileOpen
import androidx.compose.material.icons.filled.Image
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.PictureAsPdf
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.material3.Checkbox
import androidx.compose.foundation.BorderStroke
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.mlkit.vision.documentscanner.GmsDocumentScanning
import com.google.mlkit.vision.documentscanner.GmsDocumentScanningResult
import com.cryptok.choirscanner.data.Images
import com.cryptok.choirscanner.data.LabelFixes
import com.cryptok.choirscanner.data.Layouts
import com.cryptok.choirscanner.data.Section
import com.cryptok.choirscanner.data.SectionStore
import com.cryptok.choirscanner.data.StaffLayout
import com.cryptok.choirscanner.ml.LabelCheck
import androidx.compose.runtime.produceState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun Page(
    title: String,
    onBack: (() -> Unit)? = null,
    actions: @Composable () -> Unit = {},
    content: @Composable (Modifier) -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = {
                    if (onBack != null) {
                        IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
                    }
                },
                actions = { actions() },
            )
        },
    ) { padding ->
        // The app draws edge to edge, so adjustResize no longer shrinks the window for the
        // keyboard: pad for it here so text fields (section name) scroll up above it.
        content(Modifier.padding(padding).consumeWindowInsets(padding).imePadding())
    }
}

@Composable
fun BusyOverlay(vm: AppViewModel) {
    val busy by vm.busy.collectAsState()
    if (busy) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
    }
}

@Composable
fun Preview(bitmap: Bitmap?, modifier: Modifier = Modifier) {
    if (bitmap == null) return
    val small = remember(bitmap) { Images.forDisplay(bitmap).asImageBitmap() }
    Image(small, contentDescription = "Highlighted section", modifier = modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
}

// ---------------------------------------------------------------------------- Home

/**
 * Scan with the camera, open a PDF, or open photos: where a section (or its next page) comes from.
 * Usually whole pages, as many as the music runs to, read as one section; with [highlight], one
 * page at a time to highlight a section on.
 */
/** Google Play services version the ML Kit document scanner needs (its docs: 23.4.x, 203400000). */
private const val SCANNER_MIN_GMS = 203_400_000
private const val SCANNER_UNAVAILABLE =
    "The camera scanner needs a newer Google Play services. Update it, or take photos with your camera app and use Open photos."

@Composable
fun SourceButtons(vm: AppViewModel, highlight: Boolean) {
    val context = LocalContext.current
    val scanLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { res ->
        if (res.resultCode == Activity.RESULT_OK) {
            val pages = GmsDocumentScanningResult.fromActivityResultIntent(res.data)?.pages.orEmpty().map { it.imageUri }
            if (highlight) pages.firstOrNull()?.let(vm::openImage) else vm.readPhotos(pages)
        }
    }
    val pdfLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> uri?.let(vm::openPdf) }
    val imageLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri -> uri?.let(vm::openImage) }
    val imagesLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { uris -> vm.readPhotos(uris) }

    fun scan() {
        val activity = context as Activity
        // The scanner is a Google Play services module; older versions (e.g. on Android 7 phones
        // that stopped updating) start nothing and report nothing, so check first
        val gms = GoogleApiAvailability.getInstance()
        val status = gms.isGooglePlayServicesAvailable(context, SCANNER_MIN_GMS)
        if (status != ConnectionResult.SUCCESS) {
            Toast.makeText(context, SCANNER_UNAVAILABLE, Toast.LENGTH_LONG).show()
            if (gms.isUserResolvableError(status)) gms.getErrorDialog(activity, status, 0)?.show()
            return
        }
        var answered = false
        Handler(Looper.getMainLooper()).postDelayed({
            if (!answered) Toast.makeText(context, SCANNER_UNAVAILABLE, Toast.LENGTH_LONG).show()
        }, 10_000)
        val options = GmsDocumentScannerOptions.Builder()
            .setScannerMode(GmsDocumentScannerOptions.SCANNER_MODE_FULL)
            .setGalleryImportAllowed(true)
            .setPageLimit(if (highlight) 1 else MAX_WHOLE_PAGES)
            .setResultFormats(GmsDocumentScannerOptions.RESULT_FORMAT_JPEG)
            .build()
        GmsDocumentScanning.getClient(options).getStartScanIntent(activity)
            .addOnSuccessListener { answered = true; scanLauncher.launch(IntentSenderRequest.Builder(it).build()) }
            .addOnFailureListener {
                answered = true
                Toast.makeText(context, "The scanner isn't available: ${it.message}", Toast.LENGTH_LONG).show()
            }
    }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Button(onClick = ::scan, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
            Icon(Icons.Default.CameraAlt, null); Spacer(Modifier.width(8.dp)); Text(if (highlight) "Scan a page" else "Scan pages with the camera")
        }
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            FilledTonalButton(onClick = { pdfLauncher.launch(arrayOf("application/pdf")) }, modifier = Modifier.weight(1f)) {
                Icon(Icons.Default.PictureAsPdf, null); Spacer(Modifier.width(8.dp)); Text("Open a PDF")
            }
            FilledTonalButton(
                onClick = { if (highlight) imageLauncher.launch("image/*") else imagesLauncher.launch("image/*") },
                modifier = Modifier.weight(1f),
            ) {
                Icon(Icons.Default.Image, null); Spacer(Modifier.width(8.dp)); Text(if (highlight) "Open a photo" else "Open photos")
            }
        }
    }
}

@Composable
fun HomeScreen(vm: AppViewModel) {
    val sections by vm.sections.collectAsState()
    // Space each saved section takes on the phone, by id; worked out off the main thread
    val sizes by produceState(emptyMap<String, Long>(), sections) {
        value = withContext(Dispatchers.IO) { sections.associate { it.id to vm.store.diskSize(it) } }
    }
    var deleting by remember { mutableStateOf<Section?>(null) }
    deleting?.let { s -> ConfirmDelete(s, sizes[s.id], onDelete = { deleting = null; vm.delete(s) }, onKeep = { deleting = null }) }
    // A .choirscan file saved from a chat or email; most apps also open it straight into Choir Scan
    val sharedLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> uri?.let { vm.openShared(it, null) } }

    Page("Choir Scan", actions = { IconButton(onClick = { vm.go(Screen.About) }) { Icon(Icons.Default.Info, "About") } }) { mod ->
        Box(mod.fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                item {
                    Text(
                        "Scan or open your music, as many pages as it runs to, and practice your part. You pick the bars after it's read.",
                        style = MaterialTheme.typography.bodyLarge,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
                item { SourceButtons(vm, vm.highlight) }
                item {
                    // The other case: one section highlighted on a page (e.g. a busy photo), page by page
                    Row(
                        Modifier.fillMaxWidth().clickable { vm.highlight = !vm.highlight },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text("Highlight a section instead", style = MaterialTheme.typography.bodyMedium)
                            Text(
                                "Draw a box round the music on each page rather than reading whole pages.",
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                        Switch(checked = vm.highlight, onCheckedChange = { vm.highlight = it })
                    }
                }
                item {
                    TextButton(onClick = { sharedLauncher.launch(arrayOf("*/*")) }) {
                        Icon(Icons.Default.FileOpen, null); Spacer(Modifier.width(8.dp)); Text("Open a practice file someone shared")
                    }
                }
                if (sections.isNotEmpty()) {
                    item {
                        Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text("Saved sections", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                            if (sizes.size == sections.size) {
                                Text("${SectionStore.formatSize(sizes.values.sum())} in all", style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                }
                items(sections, key = { it.id }) { s ->
                    SectionCard(s, sizes[s.id], onDelete = { deleting = s }) { vm.go(Screen.Player(s)) }
                }
                item { Spacer(Modifier.size(24.dp)) }
            }
            BusyOverlay(vm)
        }
    }
}

// ---------------------------------------------------------------------------- Next page

/** The section goes on past the page just highlighted, and that was a photo or the PDF's last page. */
@Composable
fun NextPageScreen(vm: AppViewModel) {
    val n = vm.pagesBefore
    Page("Page ${n + 1} of the section", onBack = vm::backFromNextPage) { mod ->
        Box(mod.fillMaxSize()) {
            Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Text(
                    "You've highlighted ${if (n == 1) "1 page" else "$n pages"}. Scan or open the page where the section goes on; it's read as one piece with the ${if (n == 1) "page" else "pages"} before.",
                    style = MaterialTheme.typography.bodyLarge,
                )
                SourceButtons(vm, highlight = true)
                TextButton(onClick = vm::backFromNextPage) { Text("Change the last page") }
            }
            BusyOverlay(vm)
        }
    }
}

@Composable
fun SectionCard(s: Section, size: Long?, onDelete: () -> Unit, onClick: () -> Unit) {
    val thumb = remember(s.id) { Images.loadForDisplay(s.crop, maxWidth = 600, maxPixels = 2_000_000)?.asImageBitmap() }
    Card(Modifier.fillMaxWidth().clickable(onClick = onClick)) {
        Column(Modifier.padding(start = 12.dp, top = 4.dp, end = 4.dp, bottom = 12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f).padding(top = 8.dp)) {
                    Text(s.title, style = MaterialTheme.typography.titleSmall)
                    Text(sectionLine(s), style = MaterialTheme.typography.bodySmall)
                    if (size != null) Text(SectionStore.formatSize(size), style = MaterialTheme.typography.bodySmall)
                }
                IconButton(onClick = onDelete) { Icon(Icons.Default.Delete, "Delete ${s.title}") }
            }
            if (thumb != null) {
                Spacer(Modifier.size(8.dp))
                Image(thumb, null, Modifier.fillMaxWidth().padding(end = 8.dp).heightIn(max = 120.dp), contentScale = ContentScale.Crop, alignment = Alignment.TopStart)
            }
        }
    }
}

/** Asks before a saved section is deleted, saying how much space it frees. */
@Composable
fun ConfirmDelete(s: Section, size: Long?, onDelete: () -> Unit, onKeep: () -> Unit) {
    AlertDialog(
        onDismissRequest = onKeep,
        title = { Text("Delete \u201c${s.title}\u201d?") },
        text = {
            val frees = size?.let { "This frees ${SectionStore.formatSize(it)}. " } ?: ""
            Text("${frees}The scan, the music read from it and any notes you fixed are removed from this phone. This can't be undone.")
        },
        confirmButton = { TextButton(onClick = onDelete) { Text("Delete") } },
        dismissButton = { TextButton(onClick = onKeep) { Text("Keep") } },
    )
}

fun sectionLine(s: Section): String {
    val bars = "Bars ${s.barNumber(0)}–${s.barNumber(s.barCount - 1)}"
    val pages = if (s.pages > 1) " · ${s.pages} pages" else ""
    val part = s.myPart?.let { " · Your part: ${Layouts.name(it)}" } ?: ""
    val shared = if (s.imported) " · Shared with you" else ""
    return "$bars$pages · ${s.layoutLabel}$part$shared"
}

// ---------------------------------------------------------------------------- PDF pages

@Composable
fun PdfPagesScreen(vm: AppViewModel, s: Screen.PdfPages) {
    val continuing = vm.pagesBefore > 0
    // Picking several whole pages (e.g. one song out of a songbook) instead of highlighting on one
    // Whole pages are the usual case: start with every page picked, ready to read
    val startPicking = !continuing && !vm.highlight
    var picking by rememberSaveable(s.uri) { mutableStateOf(startPicking) }
    var picked by rememberSaveable(s.uri) {
        mutableStateOf(if (startPicking && s.pageCount <= MAX_WHOLE_PAGES) (0 until s.pageCount).toList() else listOf())
    }
    val title = when {
        continuing -> "Page where the section goes on"
        picking -> if (picked.isEmpty()) "Pick pages" else "${picked.size} page${if (picked.size == 1) "" else "s"} picked"
        else -> "Choose a page"
    }
    // Back steps out of whichever way of choosing wasn't the one the screen opened with
    val back = {
        when {
            picking && !startPicking -> { picking = false; picked = emptyList() }
            !picking && startPicking -> { picking = true }
            else -> vm.backFromPdfPages()
        }
    }
    BackHandler(enabled = picking != startPicking) { back() }
    Page(title, onBack = back) { mod ->
        Box(mod.fillMaxSize()) {
            Column(Modifier.fillMaxSize()) {
                LazyVerticalGrid(GridCells.Adaptive(140.dp), Modifier.weight(1f).fillMaxWidth().padding(8.dp)) {
                    if (!continuing) {
                        item(span = { GridItemSpan(maxLineSpan) }) {
                            Column(Modifier.padding(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                if (!picking) {
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        OutlinedButton(onClick = { vm.openWholePdf(s.uri, s.pageCount) }, modifier = Modifier.weight(1f)) {
                                            Text("Whole score (${s.pageCount})")
                                        }
                                        if (s.pageCount > 1) {
                                            OutlinedButton(onClick = { picking = true }, modifier = Modifier.weight(1f)) {
                                                Text("Pick pages")
                                            }
                                        }
                                    }
                                    Text(
                                        "Or tap the page where your section starts. A section can go on over several pages.",
                                        style = MaterialTheme.typography.bodySmall,
                                    )
                                } else {
                                    Text(
                                        "Tap the pages to read, e.g. the pages of one song. Pick the first and last page to fill in the pages between.",
                                        style = MaterialTheme.typography.bodySmall,
                                    )
                                    TextButton(onClick = { picking = false }) { Text("Highlight a section instead") }
                                }
                            }
                        }
                    }
                    items(s.pageCount) { i ->
                        var thumb by remember { mutableStateOf<Bitmap?>(null) }
                        LaunchedEffect(i) { thumb = runCatching { vm.pdfThumbnail(s.uri, i) }.getOrNull() }
                        val on = i in picked
                        Card(
                            Modifier.padding(6.dp).clickable {
                                if (picking) {
                                    picked = if (on) picked - i else picked + i
                                } else {
                                    vm.openPdfPage(s.uri, i)
                                }
                            },
                            border = if (on) BorderStroke(3.dp, MaterialTheme.colorScheme.primary) else null,
                        ) {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Box(Modifier.fillMaxWidth().aspectRatio(0.72f), contentAlignment = Alignment.Center) {
                                    thumb?.let { Image(it.asImageBitmap(), null, Modifier.fillMaxSize()) } ?: CircularProgressIndicator()
                                    if (picking) {
                                        Checkbox(
                                            checked = on,
                                            onCheckedChange = { picked = if (on) picked - i else picked + i },
                                            modifier = Modifier.align(Alignment.TopEnd),
                                        )
                                    }
                                }
                                Text("Page ${i + 1}", Modifier.padding(6.dp))
                            }
                        }
                    }
                }
                if (picking) PickedPagesBar(vm, s, picked) { picked = it }
            }
            BusyOverlay(vm)
        }
    }
}

/** What's picked, a shortcut to fill a range, and Read. */
@Composable
private fun PickedPagesBar(vm: AppViewModel, s: Screen.PdfPages, picked: List<Int>, setPicked: (List<Int>) -> Unit) {
    val sorted = picked.sorted()
    val gaps = sorted.size >= 2 && sorted.last() - sorted.first() + 1 > sorted.size
    HorizontalDivider()
    Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(
            if (sorted.isEmpty()) "No pages picked yet" else "Pages ${pageRanges(sorted)}",
            style = MaterialTheme.typography.bodyMedium,
        )
        if (sorted.size > MAX_WHOLE_PAGES) {
            Text("Choir Scan reads up to $MAX_WHOLE_PAGES pages at once.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (gaps) {
                OutlinedButton(onClick = { setPicked((sorted.first()..sorted.last()).toList()) }, modifier = Modifier.weight(1f)) {
                    Text("Fill ${sorted.first() + 1}–${sorted.last() + 1}")
                }
            } else if (sorted.isNotEmpty()) {
                OutlinedButton(onClick = { setPicked(emptyList()) }, modifier = Modifier.weight(1f)) { Text("Clear") }
            }
            Button(
                onClick = { vm.openPdfPages(s.uri, sorted, s.pageCount) },
                enabled = sorted.isNotEmpty() && sorted.size <= MAX_WHOLE_PAGES,
                modifier = Modifier.weight(1f),
            ) {
                Text(if (sorted.size == 1) "Read 1 page" else "Read ${sorted.size} pages")
            }
        }
    }
}

/** 0-based sorted page indices as 1-based ranges, e.g. "3–5, 8". */
internal fun pageRanges(sorted: List<Int>): String {
    val out = ArrayList<String>()
    var i = 0
    while (i < sorted.size) {
        var j = i
        while (j + 1 < sorted.size && sorted[j + 1] == sorted[j] + 1) j++
        out.add(if (j == i) "${sorted[i] + 1}" else "${sorted[i] + 1}–${sorted[j] + 1}")
        i = j + 1
    }
    return out.joinToString(", ")
}

// ---------------------------------------------------------------------------- Download / processing

@Composable
fun DownloadScreen(vm: AppViewModel, s: Screen.Download) {
    Page("One-time setup") { mod ->
        Column(mod.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Text("Choir Scan reads music on your phone. It needs to download the music-reading models once. After that, it works offline.")
            Text(s.text, style = MaterialTheme.typography.bodyMedium)
            if (s.askMobileData) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Button(onClick = vm::downloadOnMobileData) { Text("Download now") }
                    OutlinedButton(onClick = vm::waitForWifi) { Text("Wait for Wi-Fi") }
                }
            } else if (s.error == null) {
                LinearProgressIndicator(progress = { s.fraction }, modifier = Modifier.fillMaxWidth())
                OutlinedButton(onClick = vm::cancelDownload) { Text("Cancel") }
            } else {
                Text(s.error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Button(onClick = vm::retryDownload) { Text("Try again") }
                    OutlinedButton(onClick = vm::discard) { Text("Cancel") }
                }
            }
        }
    }
}

@Composable
fun ProcessingScreen(vm: AppViewModel, s: Screen.Processing) {
    val view by vm.pageView.collectAsState()
    val status by vm.pageStatus.collectAsState()
    Page("Reading the music") { mod ->
        Column(mod.fillMaxSize().padding(horizontal = 24.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(s.stage, style = MaterialTheme.typography.titleMedium)
            LinearProgressIndicator(progress = { s.fraction }, modifier = Modifier.fillMaxWidth())
            if (status.size > 1) PageStatusRow(status, view?.first, vm::pageNumber)
            val v = view
            if (v != null) {
                PageProgressImage(vm, v.first, v.second, Modifier.weight(1f, fill = false))
            } else {
                Preview(vm.cropped, Modifier.heightIn(max = 240.dp))
            }
            val refused by com.cryptok.choirscanner.work.BackgroundWork.refused.collectAsState()
            if (refused != null) {
                Text(
                    "Keep Choir Scan open until this finishes. Android didn't let it keep reading in the background this time.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                )
            } else Text(
                if (status.size > 1) {
                    "Each page takes a little while on the phone. Pages without music are skipped. " +
                        "You can leave the app or turn the screen off: it keeps going and a notification shows how far it's got."
                } else {
                    "This runs on your phone and usually takes under a minute. " +
                        "You can leave the app: it keeps going and a notification tells you when it's done."
                },
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

/** One chip per page: waiting, being read, how many lines of music it has, or no music. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PageStatusRow(status: List<AppViewModel.PageStatus>, current: Int?, pageNumber: (Int) -> Int) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        status.forEachIndexed { i, st ->
            val text = when (st) {
                AppViewModel.PageStatus.Waiting -> "Page ${pageNumber(i)}"
                AppViewModel.PageStatus.Working -> "Page ${pageNumber(i)}: looking…"
                AppViewModel.PageStatus.NoMusic -> "Page ${pageNumber(i)}: no music, skipped"
                is AppViewModel.PageStatus.Found -> "Page ${pageNumber(i)}: ${st.systems} line${if (st.systems == 1) "" else "s"}"
            }
            FilterChip(
                selected = i == current,
                onClick = {},
                label = { Text(text, style = MaterialTheme.typography.labelSmall) },
                enabled = st != AppViewModel.PageStatus.Waiting,
            )
        }
    }
}

/** The page being worked on, with the staves found on it outlined and the one being read filled in. */
@Composable
private fun PageProgressImage(vm: AppViewModel, index: Int, p: com.cryptok.choirscanner.ml.PageProgress, modifier: Modifier) {
    // Page index -> (its image for the screen, its full-size width: the staves are in full-size pixels)
    var loaded by remember { mutableStateOf<Triple<Int, Bitmap, Int>?>(null) }
    LaunchedEffect(index) {
        val file = vm.progressImage(index) ?: return@LaunchedEffect
        val got = withContext(Dispatchers.IO) {
            val w = Images.size(file).first.coerceAtLeast(1)
            Images.loadForDisplay(file, maxWidth = 1000, maxPixels = 3_000_000)?.let { Triple(index, it, w) }
        }
        if (got != null) loaded = got
    }
    val (_, shown, fullWidth) = loaded?.takeIf { it.first == index } ?: return
    val image = remember(shown) { shown.asImageBitmap() }
    val accent = MaterialTheme.colorScheme.primary
    val dim = MaterialTheme.colorScheme.outline
    Box(modifier.fillMaxWidth()) {
        Image(image, "Page ${index + 1}", Modifier.fillMaxWidth(), contentScale = ContentScale.Fit)
        Canvas(Modifier.matchParentSize()) {
            // The image is fitted (scaled to the smaller of width and height) and centred
            val f = minOf(size.width / image.width, size.height / image.height)
            val ox = (size.width - image.width * f) / 2
            val oy = (size.height - image.height * f) / 2
            val k = image.width * f / fullWidth
            p.systems.forEachIndexed { si, row ->
                row.forEachIndexed { sti, b ->
                    val active = p.active == (si to sti)
                    val tl = Offset(ox + b[0] * k, oy + b[1] * k)
                    val sz = Size((b[2] - b[0]) * k, (b[3] - b[1]) * k)
                    if (active) drawRect(accent.copy(alpha = 0.25f), tl, sz)
                    drawRect(if (active || p.active == null) accent else dim, tl, sz, style = Stroke(width = 2.dp.toPx()))
                }
            }
            if (p.skipped) drawRect(dim.copy(alpha = 0.4f))
        }
    }
}

// ---------------------------------------------------------------------------- Review

/** Staves whose notes don't sit where their label's voice usually sings: offer the label that fits. */
@Composable
private fun LabelChecksCard(vm: AppViewModel, checks: List<LabelCheck>) {
    fun name(codes: List<String>) = codes.joinToString(" + ") { Layouts.name(it) }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Check these staff labels", style = MaterialTheme.typography.titleSmall)
            checks.take(6).forEach { c ->
                val high = Layouts.name(c.suggest.first()).let { it.startsWith("Soprano") || it.startsWith("Tenor") }
                Text(
                    "Line ${c.system + 1}, staff ${c.line + 1} is labelled ${name(c.label)}, but its notes sit " +
                        "${if (high) "high" else "low"}, like a ${name(c.suggest)} part.",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
            if (checks.size > 6) Text("and ${checks.size - 6} more", style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { vm.applyLabelChecks(checks) }) {
                    Text(if (checks.size == 1) "Use ${name(checks[0].suggest)} and read again" else "Use these and read again")
                }
                TextButton(onClick = vm::reviewStaffMap) { Text("Open the staff map") }
            }
        }
    }
}

@Composable
fun ReviewScreen(vm: AppViewModel, s: Screen.Review) {
    val r = s.result
    val total = r.measures.coerceAtLeast(1)
    // A saved section read again keeps its name and bars where they still fit
    val was = vm.editing
    var count by remember { mutableIntStateOf(was?.barCount?.takeIf { it > 0 }?.coerceAtMost(barLimit(total)) ?: barLimit(total)) }
    var start by remember { mutableIntStateOf(was?.startBar ?: 0) }
    var title by remember { mutableStateOf(was?.title ?: vm.defaultTitle()) }
    var myPart by remember { mutableStateOf(vm.myPart) }
    if (start > total - count) start = (total - count).coerceAtLeast(0)

    Page("Check what was read", onBack = vm::discard) { mod ->
        Box(mod.fillMaxSize()) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Preview(vm.cropped, Modifier.heightIn(max = 220.dp))
                Text("Found $total bar${if (total == 1) "" else "s"}.", style = MaterialTheme.typography.titleMedium)
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        val mineIndices = Layouts.myVoiceIndices(myPart, r.voices.map { it.name })
                        if (r.voices.any { it.code.isNotEmpty() }) {
                            Text("Tap your part", style = MaterialTheme.typography.labelMedium)
                        }
                        r.voices.forEachIndexed { i, v ->
                            val mine = i in mineIndices
                            Row(
                                Modifier.fillMaxWidth()
                                    .clickable(enabled = v.code.isNotEmpty()) { vm.pickPartForSection(v.code); myPart = v.code }
                                    .padding(vertical = 2.dp),
                            ) {
                                Text(v.name + if (mine) " (you)" else "", Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                                Text(
                                    if (Layouts.isKeyboard(v.code)) "${v.notes} notes" else "${v.notes} notes · ${v.lyrics} with words",
                                    style = MaterialTheme.typography.bodyMedium,
                                )
                            }
                        }
                    }
                }
                if (r.labelChecks.isNotEmpty() && vm.staffMap != null) LabelChecksCard(vm, r.labelChecks)
                r.warnings.forEach { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                if (r.voices.all { it.notes == 0 }) {
                    Text("No notes were found. Try a sharper photo, or highlight whole lines of music including the clefs.", color = MaterialTheme.colorScheme.error)
                }

                HorizontalDivider()
                Text("Bars to practice: ${r.firstBar + start}–${r.firstBar + start + count - 1}" + if (MAX_BARS > 0) " (up to $MAX_BARS)" else "", style = MaterialTheme.typography.titleSmall)
                if (total > 1) {
                    Text("How many bars", style = MaterialTheme.typography.bodySmall)
                    Slider(
                        value = count.toFloat(),
                        onValueChange = { count = it.toInt().coerceIn(1, barLimit(total)) },
                        valueRange = 1f..barLimit(total).toFloat(),
                        steps = (barLimit(total) - 2).coerceAtLeast(0),
                    )
                }
                if (total > count) {
                    Text("Starting at bar", style = MaterialTheme.typography.bodySmall)
                    Slider(
                        value = start.toFloat(),
                        onValueChange = { start = it.toInt().coerceIn(0, total - count) },
                        valueRange = 0f..(total - count).toFloat(),
                        steps = (total - count - 1).coerceAtLeast(0),
                    )
                }
                OutlinedTextField(title, { title = it }, label = { Text("Name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Button(onClick = { vm.save(r, start, count, title) }, modifier = Modifier.weight(1f)) { Text("Save section") }
                    if (vm.canHighlightAgain) OutlinedButton(onClick = vm::highlightAgain) { Text("Highlight again") }
                }
            }
            BusyOverlay(vm)
        }
    }
}

// ---------------------------------------------------------------------------- Saved

@Composable
fun SavedScreen(vm: AppViewModel, section: Section) {
    val context = LocalContext.current
    val image = remember(section.id) { Images.loadForDisplay(section.crop) }
    var confirmDelete by remember { mutableStateOf(false) }
    val size by produceState<Long?>(null, section) { value = withContext(Dispatchers.IO) { vm.store.diskSize(section) } }
    val shareWithChoir = rememberShareWithChoir(vm)
    Page(section.title, onBack = vm::home, actions = {
        IconButton(onClick = { shareWithChoir(section) }) { Icon(Icons.Default.Share, "Share with your choir") }
        IconButton(onClick = { confirmDelete = true }) { Icon(Icons.Default.Delete, "Delete") }
    }) { mod ->
        Column(mod.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Button(onClick = { vm.go(Screen.Player(section)) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
                Icon(Icons.Default.PlayArrow, null); Spacer(Modifier.width(8.dp)); Text("Practice")
            }
            OutlinedButton(onClick = { shareWithChoir(section) }, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Default.Share, null); Spacer(Modifier.width(8.dp)); Text("Share with your choir")
            }
            val toCheck by produceState(0, section.id) { value = withContext(Dispatchers.IO) { barsToCheck(section) } }
            OutlinedButton(onClick = { vm.go(Screen.CheckBars(section, Screen.Saved(section))) }, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Default.Checklist, null); Spacer(Modifier.width(8.dp))
                Text(if (toCheck > 0) "Check bars ($toCheck unsure)" else "Check bars")
            }
            val flagged by produceState(0, section.id) { value = withContext(Dispatchers.IO) { flaggedBars(section) } }
            if (flagged > 0) {
                val sendFlags = rememberSendBarFlags(vm)
                OutlinedButton(onClick = { sendFlags(section) }, modifier = Modifier.fillMaxWidth()) {
                    Icon(Icons.Default.Share, null); Spacer(Modifier.width(8.dp))
                    Text("Send bars to fix ($flagged)")
                }
                Text(
                    "Sends the bars where none of the readings was right, so Choir Scan can learn to read them. It includes the score's image: send it only to yourself or the app's developer.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            OutlinedButton(onClick = { vm.fixStaffLabels(section) }, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Default.Edit, null); Spacer(Modifier.width(8.dp))
                Text("Fix who's on each staff")
            }
            val fixedStaves by produceState(0, section.id) { value = withContext(Dispatchers.IO) { LabelFixes.changed(section.dir) } }
            if (fixedStaves > 0) {
                val sendFixes = rememberSendLabelFixes(vm)
                OutlinedButton(onClick = { sendFixes(section) }, modifier = Modifier.fillMaxWidth()) {
                    Icon(Icons.Default.Share, null); Spacer(Modifier.width(8.dp))
                    Text("Send my staff fixes ($fixedStaves ${if (fixedStaves == 1) "staff" else "staves"})")
                }
                Text(
                    "Sends this page and the staff names you fixed, so Choir Scan can learn to get them right. It includes the score's image: send it only to yourself or the app's developer.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            Preview(image)
            Text(sectionLine(section), style = MaterialTheme.typography.bodyMedium)
            Text(
                "Share with your choir sends a Choir Scan file: everyone who opens it in Choir Scan gets this practice track and picks their own part. No scanning needed on their phones.",
                style = MaterialTheme.typography.bodySmall,
            )
            TextButton(onClick = { share(context, section.practiceXml, section.title) }) { Text("Export MusicXML (MuseScore and other notation apps)") }
            size?.let { Text("Takes ${SectionStore.formatSize(it)} on this phone", style = MaterialTheme.typography.bodySmall) }
            if (confirmDelete) {
                ConfirmDelete(section, size, onDelete = { confirmDelete = false; vm.delete(section) }, onKeep = { confirmDelete = false })
            }
        }
    }
}

fun share(context: android.content.Context, file: File, title: String) {
    if (!file.exists()) {
        Toast.makeText(context, "File not found", Toast.LENGTH_SHORT).show()
        return
    }
    val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
    val intent = Intent(Intent.ACTION_SEND).apply {
        type = "application/vnd.recordare.musicxml+xml"
        putExtra(Intent.EXTRA_STREAM, uri)
        putExtra(Intent.EXTRA_SUBJECT, title)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    context.startActivity(Intent.createChooser(intent, "Share MusicXML"))
}

// ---------------------------------------------------------------------------- Failed

@Composable
fun FailedScreen(vm: AppViewModel, s: Screen.Failed) {
    var details by remember { mutableStateOf(false) }
    Page("Something went wrong", onBack = vm::discard) { mod ->
        Column(mod.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(s.message)
            Text("Tips: highlight whole lines of music including the clefs at the start, and keep the photo flat and sharp.", style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                if (vm.page != null && !vm.wholeScore) Button(onClick = vm::highlightAgain) { Text("Highlight again") }
                if (vm.wholeScore && vm.pagesBefore > 0) Button(onClick = vm::highlightInstead) { Text("Highlight a section") }
                OutlinedButton(onClick = vm::discard) { Text("Start over") }
            }
            if (s.detail != null) {
                TextButton(onClick = { details = !details }) { Text(if (details) "Hide details" else "Show details") }
                if (details) Text(s.detail, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
            }
        }
    }
}
