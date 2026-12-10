package com.cryptok.choirscanner.ui

import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.BitmapRegionDecoder
import android.graphics.Rect
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Flag
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.webkit.WebViewAssetLoader
import com.cryptok.choirscanner.data.SavedReading
import com.cryptok.choirscanner.data.Section
import com.cryptok.choirscanner.player.BarChoices
import com.cryptok.choirscanner.player.BarChoices.Bar
import com.cryptok.choirscanner.player.PlayerEngine
import com.cryptok.choirscanner.player.PracticeScore
import com.cryptok.choirscanner.player.SnippetFrame
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.math.roundToInt

/** Other likely readings of the bars the reader was unsure of (choirscan/candidates.py). */
val Section.candidates get() = File(dir, "candidates.json")

/** What the user chose for each unsure bar (see [BarChoices]). */
val Section.checks get() = File(dir, "checks.json")

/** The unsure bars of a section, in score order; empty if the section was read before readings were kept. */
fun unsureBars(section: Section): List<Bar> {
    if (!section.candidates.exists()) return emptyList()
    val parts = runCatching { PracticeScore.load(section.practiceXml).voices.map { it.id } }.getOrDefault(emptyList())
    return runCatching {
        BarChoices.parse(section.candidates.readText(), section.startBar, section.barCount, parts)
    }.getOrDefault(emptyList())
}

fun readChecks(section: Section): Map<String, Int> =
    BarChoices.readChecks(section.checks.takeIf { it.exists() }?.readText())

/** How many unsure bars still need an answer (for the section page). */
fun barsToCheck(section: Section): Int {
    val checks = readChecks(section)
    return unsureBars(section).count { it.key !in checks }
}

/** How many bars the user said none of the readings was right (for "Send bars to fix"). */
fun flaggedBars(section: Section): Int = readChecks(section).count { it.value == BarChoices.NONE }

private class CheckLoaded(val bars: List<Bar>, val names: Map<String, String>)

/**
 * Check bars: one unsure bar at a time, the printed bar cut from the scan on top and up to three
 * readings drawn as music underneath, each with Play. The user taps the right one, or "None of
 * these" (kept to send as a test case). Choosing saves the bar into the section at once.
 */
@Composable
fun CheckBarsScreen(vm: AppViewModel, section: Section, back: Screen) {
    val loaded by produceState<Result<CheckLoaded>?>(null, section.id) {
        value = withContext(Dispatchers.IO) {
            runCatching {
                val score = PracticeScore.load(section.practiceXml)
                CheckLoaded(unsureBars(section), score.voices.associate { it.id to it.name })
            }
        }
    }
    val l = loaded
    when {
        l == null -> Page("Check bars", onBack = { vm.go(back) }) { Box(it.fillMaxSize()) }
        l.isFailure -> Page("Check bars", onBack = { vm.go(back) }) {
            Text("Couldn't open this section: ${l.exceptionOrNull()?.message}", modifier = it.padding(16.dp))
        }
        l.getOrThrow().bars.isEmpty() -> Page("Check bars", onBack = { vm.go(back) }) {
            Text(
                if (section.candidates.exists()) {
                    "The reader was sure of every bar in this section. Nothing to check."
                } else {
                    "This section was read before Choir Scan kept other readings of unsure bars. " +
                        "Use \"Fix who's on each staff\" and read it again to check its bars."
                },
                modifier = it.padding(16.dp),
            )
        }
        else -> Checker(vm, section, back, l.getOrThrow())
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun Checker(vm: AppViewModel, section: Section, back: Screen, data: CheckLoaded) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val saving = remember { Mutex() }
    val bars = data.bars
    var checks by remember { mutableStateOf(readChecks(section)) }
    var index by remember { mutableIntStateOf(bars.indexOfFirst { it.key !in checks }.coerceAtLeast(0)) }
    val bar = bars[index]
    val done = bars.count { it.key in checks }

    // ---- The printed bar, cut from the scan at full resolution
    // (null while loading; a failed cut keeps the text line in its place, so the screen doesn't jump)
    val printed by produceState<Result<Snippet?>?>(null, bar.key) {
        value = null
        value = Result.success(withContext(Dispatchers.IO) { bar.box?.let { cropBar(section, it) } })
    }

    // ---- One-bar scores of the readings, for drawing and playing
    val minis by produceState<List<String>?>(null, bar.key) {
        value = withContext(Dispatchers.IO) {
            runCatching {
                val xml = section.practiceXml.readText()
                bar.readings.indices.map { BarChoices.miniScore(xml, section.startBar, bar, it) }
            }.getOrNull()
        }
    }

    // ---- Playing a reading
    var engine by remember { mutableStateOf<PlayerEngine?>(null) }
    DisposableEffect(Unit) { onDispose { engine?.release() } }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { engine?.pause() }
    fun play(i: Int) {
        val xml = minis?.getOrNull(i) ?: return
        engine?.release()
        engine = runCatching {
            val score = PracticeScore.parse(xml.byteInputStream())
            PlayerEngine(context.applicationContext, score).also { it.play(0.0, withCountIn = false) }
        }.getOrNull()
    }

    fun decide(pick: Int) {
        engine?.pause()
        val key = bar.key
        val previous = checks[key]
        val next = checks + (key to pick)
        checks = next
        scope.launch(Dispatchers.IO) { saving.withLock {
            // "None of these" keeps whatever is in the score now; a reading replaces the bar's notes
            if (pick != BarChoices.NONE && pick != (previous ?: 0)) {
                val xml = BarChoices.apply(section.practiceXml.readText(), section.startBar, bar, pick)
                writeAtomically(section.practiceXml, xml)
                if (section.positions.exists()) {
                    writeAtomically(
                        section.positions,
                        BarChoices.positionsAfter(section.positions.readText(), xml, section.startBar, bar),
                    )
                }
            }
            writeAtomically(section.checks, BarChoices.writeChecks(next))
        } }
        // On to the next bar still to check, if any
        val after = (1..bars.size).map { (index + it) % bars.size }.firstOrNull { bars[it].key !in next }
        if (after != null) index = after
    }

    // ---- The readings page (Verovio in a WebView, see assets/score/bars.html)
    var webReady by remember { mutableStateOf(false) }
    val current = remember { arrayOfNulls<String>(1) }
    val pickRef = remember { arrayOf<(Int) -> Unit>({}) }
    val playRef = remember { arrayOf<(Int) -> Unit>({}) }
    pickRef[0] = { decide(it) }
    playRef[0] = { play(it) }
    val web = remember {
        val main = Handler(Looper.getMainLooper())
        val bridge = object {
            @JavascriptInterface
            fun bar(): String = current[0] ?: ""

            @JavascriptInterface
            fun play(i: Int) { main.post { playRef[0](i) } }

            @JavascriptInterface
            fun pick(i: Int) { main.post { pickRef[0](i) } }

            @JavascriptInterface
            fun ready(ok: Boolean, message: String) { main.post { webReady = true } }
        }
        val assets = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(context))
            .build()
        WebView(context).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = false
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            setBackgroundColor(android.graphics.Color.WHITE)
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                    assets.shouldInterceptRequest(request.url)
                        ?: WebResourceResponse("text/plain", "utf-8", 404, "Not found", emptyMap(), "".byteInputStream())

                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true

                override fun onPageFinished(view: WebView, url: String) {
                    webReady = true
                }
            }
            addJavascriptInterface(bridge, "ChoirScan")
            loadUrl("https://${WebViewAssetLoader.DEFAULT_DOMAIN}/assets/score/bars.html")
        }
    }
    DisposableEffect(web) {
        onDispose {
            web.removeJavascriptInterface("ChoirScan")
            web.destroy()
        }
    }
    val picked = checks[bar.key]
    LaunchedEffect(web, webReady, minis, picked) {
        val m = minis ?: return@LaunchedEffect
        if (!webReady) return@LaunchedEffect
        current[0] = JSONObject()
            .put("picked", picked ?: -2)
            .put(
                "readings",
                JSONArray(bar.readings.mapIndexed { i, r -> JSONObject().put("label", r.label).put("xml", m[i]) }),
            )
            .toString()
        web.evaluateJavascript("cs.show()", null)
    }

    Page("Check bars", onBack = { vm.go(back) }) { mod ->
        Column(mod.fillMaxSize()) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = { index = (index - 1 + bars.size) % bars.size }, enabled = bars.size > 1) {
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, "Previous bar")
                }
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(
                        "Bar ${section.barNumber(bar.measure - section.startBar)} · ${data.names[bar.part] ?: bar.part}",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        "${index + 1} of ${bars.size} · $done checked",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                IconButton(onClick = { index = (index + 1) % bars.size }, enabled = bars.size > 1) {
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, "Next bar")
                }
            }
            Text(
                "On your page (pinch to zoom, double-tap to zoom in):",
                style = MaterialTheme.typography.labelMedium,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            val snippet = printed?.getOrNull()
            if (snippet != null) {
                SnippetView(snippet, Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp))
            } else {
                Text(
                    if (printed == null) "Finding the bar…" else "This bar couldn't be found on the page.",
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                )
            }
            Text(
                if (bar.readings.size > 1) "Which reading matches it?" else "Is this reading right?",
                style = MaterialTheme.typography.labelMedium,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            AndroidView(factory = { web }, modifier = Modifier.weight(1f).fillMaxWidth())
            val flagged = picked == BarChoices.NONE
            val noneLabel = if (bar.readings.size > 1) "None of these" else "It's wrong"
            if (flagged) {
                Button(
                    onClick = { decide(BarChoices.NONE) },
                    modifier = Modifier.fillMaxWidth().padding(12.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                ) { Icon(Icons.Default.Flag, null); Spacer(Modifier.width(8.dp)); Text("$noneLabel (flagged)") }
            } else {
                OutlinedButton(onClick = { decide(BarChoices.NONE) }, modifier = Modifier.fillMaxWidth().padding(12.dp)) {
                    Icon(Icons.Default.Flag, null); Spacer(Modifier.width(8.dp)); Text(noneLabel)
                }
            }
            if (done == bars.size) {
                Text(
                    "All ${bars.size} bars checked." +
                        if (checks.values.any { it == BarChoices.NONE }) " Bars you flagged can be sent from the section page." else "",
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 12.dp),
                )
            }
        }
    }
}

/** The bar cut from the page, with the bar itself ([target], in [image] pixels) and a little around it. */
private class Snippet(val image: Bitmap, val target: SnippetFrame.R)

/**
 * The bar's part of crop.png and the page around it (see [SnippetFrame]). A section joined from
 * several pages is cut from the page it's on (page1.png, ...): a whole score's crop.png is very
 * tall, and slow or impossible to cut a piece from.
 */
private fun cropBar(section: Section, box: BarChoices.Box): Snippet? = runCatching {
    val v = box.view
    val target = SnippetFrame.target(
        SnippetFrame.R(box.x0, box.y0, box.x1, box.y1),
        v?.let { SnippetFrame.R(it.x0, it.y0, it.x1, it.y1) },
    )
    val pages = SavedReading.pages(section.dir)
    val (file, inFile) = if (pages != null && pages.size > 1) {
        val cy = target.cy
        val page = pages.lastOrNull { it.at.top <= cy } ?: pages.first()
        val at = page.at
        page.file to target.offset(-at.left.toFloat(), -at.top.toFloat()).scaled(1f / at.scale)
    } else {
        section.crop to target
    }
    decodeRegion(file, inFile)
}.getOrNull()

/** [target] and the page around it, cut from [file]; big cut-outs are read at a lower resolution. */
private fun decodeRegion(file: File, target: SnippetFrame.R): Snippet? {
    val decoder = if (Build.VERSION.SDK_INT >= 31) {
        BitmapRegionDecoder.newInstance(file.absolutePath)
    } else {
        @Suppress("DEPRECATION")
        BitmapRegionDecoder.newInstance(file.absolutePath, false)
    } ?: return null
    try {
        val w = decoder.width.toFloat()
        val h = decoder.height.toFloat()
        val t = target.clampTo(w, h)
        if (t.w < 1 || t.h < 1) return null
        val c = SnippetFrame.context(t).clampTo(w, h)
        val rect = Rect(c.x0.toInt(), c.y0.toInt(), c.x1.toInt(), c.y1.toInt())
        if (rect.width() <= 0 || rect.height() <= 0) return null
        var sample = 1
        while (maxOf(rect.width(), rect.height()) / sample > MAX_SNIPPET_PX) sample *= 2
        val bitmap = decoder.decodeRegion(rect, BitmapFactory.Options().apply { inSampleSize = sample }) ?: return null
        val k = bitmap.width.toFloat() / rect.width()
        return Snippet(bitmap, t.offset(-rect.left.toFloat(), -rect.top.toFloat()).scaled(k))
    } finally {
        decoder.recycle()
    }
}

/** Longest side of the cut-out before it is read at half resolution (memory). */
private const val MAX_SNIPPET_PX = 3000

/**
 * The printed bar, filling the frame at first; pinch to zoom, drag to look around, double-tap
 * to zoom in there (or back to the bar). The frame's height follows the bar's shape.
 */
@Composable
private fun SnippetView(snippet: Snippet, modifier: Modifier = Modifier) {
    val image = remember(snippet) { snippet.image.asImageBitmap() }
    val iw = snippet.image.width.toFloat()
    val ih = snippet.image.height.toFloat()
    BoxWithConstraints(modifier) {
        val density = LocalDensity.current
        val vwDp = maxWidth
        val vhDp = (vwDp * (snippet.target.h / snippet.target.w)).coerceIn(150.dp, 260.dp)
        val vw = with(density) { vwDp.toPx() }
        val vh = with(density) { vhDp.toPx() }
        val fit = remember(snippet, vw, vh) {
            val f = SnippetFrame.fit(snippet.target, vw, vh)
            SnippetFrame.clamp(f, iw, ih, vw, vh)
        }
        val min = SnippetFrame.minScale(iw, ih, vw, vh, fit.scale)
        val max = SnippetFrame.maxScale(fit.scale)
        var t by remember(snippet, vw, vh) { mutableStateOf(fit) }
        Canvas(
            Modifier
                .fillMaxWidth()
                .height(vhDp)
                .clipToBounds()
                .background(Color.White)
                .pointerInput(snippet, vw, vh) {
                    detectTransformGestures { centroid, pan, zoom, _ ->
                        t = SnippetFrame.gesture(t, zoom, centroid.x, centroid.y, pan.x, pan.y, iw, ih, vw, vh, min, max)
                    }
                }
                .pointerInput(snippet, vw, vh) {
                    detectTapGestures(onDoubleTap = { p ->
                        t = if (t.scale > fit.scale * 1.2f) {
                            fit
                        } else {
                            SnippetFrame.gesture(t, 2.5f, p.x, p.y, 0f, 0f, iw, ih, vw, vh, min, max)
                        }
                    })
                },
        ) {
            drawImage(
                image,
                dstOffset = IntOffset(t.dx.roundToInt(), t.dy.roundToInt()),
                dstSize = IntSize((iw * t.scale).roundToInt(), (ih * t.scale).roundToInt()),
                filterQuality = FilterQuality.High,
            )
        }
    }
}

internal fun writeAtomically(file: File, text: String) {
    val tmp = File(file.parentFile, file.name + ".tmp")
    tmp.writeText(text)
    if (!tmp.renameTo(file)) {
        file.writeText(text)
        tmp.delete()
    }
}
