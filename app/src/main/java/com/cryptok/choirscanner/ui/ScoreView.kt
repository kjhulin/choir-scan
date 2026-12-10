package com.cryptok.choirscanner.ui

import android.annotation.SuppressLint
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.webkit.WebViewAssetLoader
import com.cryptok.choirscanner.data.SectionStore
import com.cryptok.choirscanner.player.PracticeScore
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Color of your part's sounding notes, the same orange the scan view uses. */
val MineColor = Color(0xFFE65100)

/**
 * The practice MusicXML engraved as clean sheet music (Verovio in a WebView, fully offline, see
 * assets/score/README.md), with the sounding notes of every part lit up. Times come from [score], the timeline
 * the audio plays, so the highlight can't drift from what you hear.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun ScoreView(
    musicXml: File,
    score: PracticeScore,
    /** False while the scan is shown: the page stays loaded (no re-engraving) and keeps following playback. */
    visible: Boolean,
    mine: Int,
    /** How to draw the music (staves, lyrics, spacing...); changing it re-engraves in place. */
    layout: MusicLayout,
    q: Double,
    loop: ClosedFloatingPointRange<Double>?,
    otherColor: Color,
    modifier: Modifier,
    onTapBar: (Double) -> Unit,
    onDragLoop: (Double, Double) -> Unit,
    onFailed: (String) -> Unit,
) {
    val context = LocalContext.current
    val tap by rememberUpdatedState(onTapBar)
    val drag by rememberUpdatedState(onDragLoop)
    val failed by rememberUpdatedState(onFailed)
    val mineNow by rememberUpdatedState(mine)
    val layoutNow by rememberUpdatedState(layout)
    var ready by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    val web = remember(musicXml) {
        val main = Handler(Looper.getMainLooper())
        val prefs = context.getSharedPreferences("choirscan", Context.MODE_PRIVATE)
        val cache = ScoreCache(context, musicXml)
        val bridge = object {
            @JavascriptInterface
            fun musicXml(): String = musicXml.readText()

            @JavascriptInterface
            fun cached(width: Double, zoom: Double, layoutKey: String): String = cache.read(width, zoom, layoutKey) ?: ""

            @JavascriptInterface
            fun saveCache(width: Double, zoom: Double, layoutKey: String, json: String) = cache.write(width, zoom, layoutKey, json)

            @JavascriptInterface
            fun config(): String = JSONObject()
                .put("barStarts", JSONArray(score.barStarts))
                .put("mine", mineNow)
                .put("layout", JSONObject(layoutNow.toJson()))
                .put("mineColor", hex(MineColor))
                .put("otherColor", hex(otherColor))
                .put("zoom", prefs.getFloat("score_zoom", 1f).toDouble())
                .toString()

            @JavascriptInterface
            fun ready(ok: Boolean, message: String) {
                main.post {
                    ready = ok
                    if (!ok) { error = message; failed(message) }
                }
            }

            @JavascriptInterface
            fun seek(q: Double) {
                main.post { tap(q) }
            }

            @JavascriptInterface
            fun loop(a: Double, b: Double) {
                main.post { if (b > a) drag(a, b) }
            }

            @JavascriptInterface
            fun saveZoom(z: Double) {
                prefs.edit().putFloat("score_zoom", z.toFloat()).apply()
            }
        }
        // Served from the APK's assets over the asset loader's https origin, never from the network
        val assets = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(context))
            .build()
        WebView(context).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = false
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.setSupportZoom(false)
            settings.builtInZoomControls = false
            setBackgroundColor(android.graphics.Color.WHITE)
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                    assets.shouldInterceptRequest(request.url)
                        ?: WebResourceResponse("text/plain", "utf-8", 404, "Not found", emptyMap(), "".byteInputStream())

                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
            }
            addJavascriptInterface(bridge, "ChoirScan")
            loadUrl("https://${WebViewAssetLoader.DEFAULT_DOMAIN}/assets/score/score.html")
        }
    }
    DisposableEffect(web) {
        onDispose {
            web.removeJavascriptInterface("ChoirScan")
            web.destroy()
        }
    }

    // Keep the page in step with playback
    LaunchedEffect(web, ready, q) { if (ready) web.evaluateJavascript("cs.time($q)", null) }
    LaunchedEffect(web, ready, mine) { if (ready) web.evaluateJavascript("cs.setMine($mine)", null) }
    LaunchedEffect(web, ready, layout) {
        if (ready) web.evaluateJavascript("cs.setLayout(${JSONObject.quote(layout.toJson())})", null)
    }
    LaunchedEffect(web, ready, loop) {
        if (ready) web.evaluateJavascript(if (loop == null) "cs.setLoop(null)" else "cs.setLoop(${loop.start}, ${loop.endInclusive})", null)
    }

    val err = error
    if (err != null) {
        if (visible) Box(modifier) {
            Text("Couldn't draw clean music for this section ($err). Switch to Scan to follow along on your page.", modifier = Modifier.padding(16.dp))
        }
    } else {
        AndroidView(
            factory = { web },
            modifier = modifier,
            update = { it.visibility = if (visible) View.VISIBLE else View.INVISIBLE },
        )
    }
}

private fun hex(c: Color) = String.format("#%06X", c.toArgb() and 0xFFFFFF)

/**
 * The engraved page of one section, saved in the app's cache folder so reopening the player doesn't engrave
 * again. Keyed by the MusicXML's content (so fixing notes re-engraves), the page width, the zoom, the layout
 * settings (score.html's layoutKey) and the engraver version. One file per section; a newer key overwrites it.
 */
private class ScoreCache(context: Context, private val xml: File) {
    private val file = SectionStore.scoreCacheFile(context.cacheDir, xml)
    private val dir = file.parentFile!!
    private val content by lazy { runCatching { SectionStore.sha1(xml.readBytes()) }.getOrDefault("") }

    private fun key(width: Double, zoom: Double, layout: String) =
        "$VERSION|$content|${width.toInt()}|${"%.3f".format(java.util.Locale.ROOT, zoom)}|${layout.replace("\n", " ")}"

    fun read(width: Double, zoom: Double, layout: String): String? = runCatching {
        if (!file.exists()) return null
        file.bufferedReader().use { r ->
            if (r.readLine() != key(width, zoom, layout)) null else r.readText()
        }
    }.getOrNull()

    fun write(width: Double, zoom: Double, layout: String, json: String) {
        runCatching {
            dir.mkdirs()
            val tmp = File(dir, file.name + ".tmp")
            tmp.writeText(key(width, zoom, layout) + "\n" + json)
            tmp.renameTo(file)
        }
    }

    private companion object {
        /** Bump when score.html or Verovio changes what gets saved. */
        const val VERSION = "verovio-6.4.1/3"
    }
}
