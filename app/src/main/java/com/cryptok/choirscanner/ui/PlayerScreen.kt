package com.cryptok.choirscanner.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.AudioFile
import androidx.compose.material.icons.filled.MusicNote
import androidx.compose.material.icons.filled.Checklist
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Repeat
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.SkipPrevious
import androidx.compose.material.icons.filled.TextFields
import androidx.compose.material.icons.filled.Tune
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.FilledIconToggleButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconToggleButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RangeSlider
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.cryptok.choirscanner.data.Images
import com.cryptok.choirscanner.data.Layouts
import com.cryptok.choirscanner.data.Section
import com.cryptok.choirscanner.player.Instrument
import com.cryptok.choirscanner.player.Level
import com.cryptok.choirscanner.player.PlayerEngine
import com.cryptok.choirscanner.player.PracticeScore
import com.cryptok.choirscanner.player.ScanMap
import com.cryptok.choirscanner.player.TrackSettings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

/** Quick learning levels: how loud your part is against the others. */
private enum class Mix(val label: String) {
    JustMe("Just me"), MeLouder("Me louder"), AllEqual("All equal"), WithoutMe("Without me");

    fun level(voice: Int, mine: Int): Level = when (this) {
        JustMe -> if (voice == mine) Level.Loud else Level.Off
        MeLouder -> if (voice == mine) Level.Loud else Level.Soft
        AllEqual -> Level.Loud
        WithoutMe -> if (voice == mine) Level.Off else Level.Loud
    }
}

/** What the player shows above the controls. */
private enum class PlayerView(val label: String) { Clean("Clean score"), Scan("Scan") }

private class Loaded(val score: PracticeScore, val map: ScanMap?, val image: Bitmap?)

@Composable
fun PlayerScreen(vm: AppViewModel, section: Section) {
    val loaded by produceState<Result<Loaded>?>(null, section.id) {
        value = withContext(Dispatchers.IO) {
            runCatching {
                val score = PracticeScore.load(section.practiceXml)
                require(score.voices.isNotEmpty() && score.length > 0) { "The section has no notes" }
                Loaded(score, ScanMap.load(section.positions, score, section.startBar), Images.loadForDisplay(section.crop))
            }
        }
    }
    val shareWithChoir = rememberShareWithChoir(vm)
    var exportOpen by remember { mutableStateOf(false) }
    Page(section.title, onBack = { vm.go(Screen.Saved(section)) }, actions = {
        if (loaded?.isSuccess == true) IconButton(onClick = { exportOpen = true }) { Icon(Icons.Default.AudioFile, "Export practice track") }
        IconButton(onClick = { shareWithChoir(section) }) { Icon(Icons.Default.Share, "Share with your choir") }
        IconButton(onClick = { vm.go(Screen.CheckBars(section, Screen.Player(section))) }) { Icon(Icons.Default.Checklist, "Check bars") }
    }) { mod ->
        val l = loaded
        when {
            l == null -> Box(mod.fillMaxSize())
            l.isFailure -> Text(
                "Couldn't open this section for playing: ${l.exceptionOrNull()?.message}",
                modifier = mod.padding(16.dp),
            )
            else -> Player(
                section, l.getOrThrow(), mod, onPickPart = { vm.setMyPart(section, it) },
                exportOpen = exportOpen, onExportClosed = { exportOpen = false },
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)
@Composable
private fun Player(
    section: Section,
    data: Loaded,
    modifier: Modifier,
    onPickPart: (String?) -> Unit,
    exportOpen: Boolean = false,
    onExportClosed: () -> Unit = {},
) {
    val context = LocalContext.current
    val score = data.score
    val engine = remember(section.id) { runCatching { PlayerEngine(context.applicationContext, score) } }
    val e = engine.getOrNull()
    if (e == null) {
        Text("The player couldn't start: ${engine.exceptionOrNull()?.message}", modifier = modifier.padding(16.dp))
        return
    }
    DisposableEffect(e) { onDispose { e.release() } }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { e.pause() }

    val voiceNames = remember(score) { score.voices.map { it.name } }
    val partChoices = remember(score) { Layouts.playerChoices(voiceNames) }
    // Your part can be changed any time here (each singer of a shared section picks their own)
    val mine = remember(section.myPart) { Layouts.myVoiceIndices(section.myPart, voiceNames) }
    val mineIndex = mine.firstOrNull() ?: -1
    val focus = mineIndex.coerceAtLeast(0)
    // Volume of each voice, 0..1. The Loud/Soft/Off buttons and the volume bars both set it.
    val levels = remember(section.myPart) {
        mutableStateListOf(*Array(score.voices.size) { (if (mine.isEmpty() || it in mine) Level.Loud else Level.Soft).volume })
    }
    var askPart by remember { mutableStateOf(section.askPart && partChoices.size > 1) }
    if (askPart) {
        PartDialog(partChoices, section.myPart, onDismiss = { askPart = false }) { askPart = false; onPickPart(it) }
    }
    val hasKeyboard = score.voices.any { it.keyboard != null }
    val hasSung = score.voices.any { it.keyboard == null }
    LaunchedEffect(section.myPart) { levels.forEachIndexed { i, v -> e.setVolume(i, v) } }

    var pos by remember { mutableDoubleStateOf(0.0) }
    var playing by remember { mutableStateOf(false) }
    var bpm by remember { mutableFloatStateOf(e.bpm.toFloat()) }
    var instrument by remember { mutableStateOf(Instrument.Piano) }
    var countIn by remember { mutableStateOf(true) }
    var looping by remember { mutableStateOf(false) }
    var loopBars by remember { mutableStateOf(0f..score.bars.toFloat()) }
    var showMix by remember { mutableStateOf(false) }
    var showLayout by remember { mutableStateOf(false) }
    // While playing, most controls fold away so the music gets the screen; the chevron opens them again
    var drawerOpen by remember { mutableStateOf(false) }
    fun setVolume(i: Int, v: Float) { levels[i] = v; e.setVolume(i, v) }
    var drag by remember { mutableStateOf<Float?>(null) }
    val prefs = remember { context.getSharedPreferences("choirscan", android.content.Context.MODE_PRIVATE) }
    var volumeBars by remember { mutableStateOf(prefs.getBoolean("mixer_bars", false)) }
    var musicLayout by remember { mutableStateOf(MusicLayout.load(prefs)) }
    // The verse picked in Music layout also picks its rhythm: its own syllables on tied notes are
    // sung again, and the small notes printed for it replace the normal ones
    val timed = remember(score, musicLayout.verse) { score.forVerse(musicLayout.verse) }
    LaunchedEffect(e, timed) { e.setNotes(timed) }
    var view by remember {
        mutableStateOf(PlayerView.entries.firstOrNull { it.name == prefs.getString("player_view", null) } ?: PlayerView.Clean)
    }

    LaunchedEffect(e) {
        while (true) {
            withFrameNanos { }
            pos = e.position()
            playing = e.playing
        }
    }
    // Keep the phone awake only while a track is actually playing; pausing, stopping
    // or leaving the player lets the screen time out normally again.
    val hostView = LocalView.current
    DisposableEffect(playing) {
        hostView.keepScreenOn = playing
        onDispose { hostView.keepScreenOn = false }
    }
    fun applyLoop() {
        e.loop = if (looping) {
            val a = loopBars.start.roundToInt().coerceIn(0, score.bars - 1)
            val b = loopBars.endInclusive.roundToInt().coerceIn(a + 1, score.bars)
            score.barStarts[a]..score.barStarts[b]
        } else null
    }

    val shown = pos.coerceAtLeast(0.0)
    val bar = score.barAt(shown)

    if (exportOpen) {
        // Name the mix the way the learning-level buttons do, for the file name ("Alto louder")
        val part = voiceNames.getOrNull(mineIndex)
        val mix = if (mineIndex >= 0) Mix.entries.firstOrNull { m -> levels.indices.all { levels[it] == m.level(it, mineIndex).volume } } else null
        val mixLabel = when {
            part != null && mix == Mix.JustMe -> "$part only"
            part != null && mix == Mix.MeLouder -> "$part louder"
            part != null && mix == Mix.WithoutMe -> "Without $part"
            levels.all { it == levels.first() } -> "All parts"
            else -> "Custom mix"
        }
        val sound = if (hasSung) instrument.label else score.voices.mapNotNull { it.keyboard }.distinct().joinToString(" and ")
        val a = loopBars.start.roundToInt().coerceIn(0, score.bars - 1)
        val b = loopBars.endInclusive.roundToInt().coerceIn(a + 1, score.bars)
        ExportTrackDialog(
            practiceXml = section.practiceXml,
            score = timed,
            title = section.title,
            settings = TrackSettings(levels.toList(), instrument, bpm.toDouble(), countIn, 0.0, score.length),
            mixLabel = mixLabel,
            sound = sound,
            loopRange = if (looping) score.barStarts[a]..score.barStarts[b] else null,
            loopBars = if (looping) "${section.barNumber(a)}-${section.barNumber(b - 1)}" else null,
            onDismiss = onExportClosed,
        )
    }

    // The controls (and the Music layout or Voices panel under them) never take more than about half the
    // screen; past that they scroll, so the music keeps its room and nothing is drawn over it
    BoxWithConstraints(modifier.fillMaxSize()) {
    val maxControls = maxHeight * 0.55f
    val controlsScroll = rememberScrollState()
    LaunchedEffect(showLayout, showMix) {
        // A panel just opened at the bottom: bring it into view
        if (showLayout || showMix) {
            withFrameNanos { } // after the panel is laid out
            controlsScroll.animateScrollTo(controlsScroll.maxValue)
        }
    }
    Column(Modifier.fillMaxSize()) {
        // ---- The music: clean engraved score (default) or the scan with the moving line
        val hasScan = data.image != null
        val full = !playing || drawerOpen
        val clean = view == PlayerView.Clean || !hasScan
        val tapBar: (Double) -> Unit = { q ->
            // Start from the beginning of the tapped bar
            val start = score.barStarts[score.barAt(q)]
            if (playing) e.seek(start) else e.play(start)
        }
        val dragLoop: (Double, Double) -> Unit = { q1, q2 ->
            val a = score.barAt(minOf(q1, q2))
            val b = score.barAt(maxOf(q1, q2) - 1e-6) + 1
            loopBars = a.toFloat()..b.toFloat()
            looping = true
            applyLoop()
        }
        // Stays put while playing: when it folded away the music jumped up under the finger, so a tap meant for
        // the top of the screen landed on a bar and moved playback there
        if (hasScan) {
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp)) {
                PlayerView.entries.forEachIndexed { i, v ->
                    SegmentedButton(
                        selected = v == view,
                        onClick = { view = v; prefs.edit().putString("player_view", v.name).apply() },
                        shape = SegmentedButtonDefaults.itemShape(i, PlayerView.entries.size),
                    ) { Text(v.label) }
                }
            }
        }
        // Once the clean score has been shown it stays loaded under the scan, so flipping between the two
        // to compare doesn't engrave it again.
        var cleanLoaded by remember { mutableStateOf(false) }
        SideEffect { if (clean) cleanLoaded = true }
        Box(Modifier.weight(1f).fillMaxWidth().clipToBounds()) {
            if (clean || cleanLoaded) {
                ScoreView(
                    section.practiceXml, score, clean, mineIndex, musicLayout, shown, e.loop.takeIf { looping },
                    MaterialTheme.colorScheme.primary,
                    Modifier.fillMaxSize(),
                    onTapBar = tapBar,
                    onDragLoop = dragLoop,
                    onFailed = { },
                )
            }
            if (!clean) {
                ScanView(
                    data, score, focus, shown, e.loop.takeIf { looping },
                    Modifier.fillMaxSize(),
                    onTapBar = tapBar,
                    onDragLoop = { q1, q2 ->
                        val a = score.barAt(minOf(q1, q2))
                        val b = score.barAt(maxOf(q1, q2)) + 1
                        loopBars = a.toFloat()..b.toFloat()
                        looping = true
                        applyLoop()
                    },
                )
            }
        }

        HorizontalDivider()

        Column(Modifier.fillMaxWidth().heightIn(max = maxControls).verticalScroll(controlsScroll, flingBehavior = rememberQuickStopFling())) {
        // ---- Position and transport (folded to one row while playing, unless the drawer is open)
        Column(Modifier.padding(horizontal = 12.dp)) {
            if (full) Slider(
                value = drag ?: shown.toFloat(),
                onValueChange = { drag = it },
                onValueChangeFinished = { drag?.let { e.seek(it.toDouble()) }; drag = null },
                valueRange = 0f..score.length.toFloat(),
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    if (pos < 0) "Count-in…" else "Bar ${section.barNumber(bar)}",
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.weight(1f),
                )
                IconButton(onClick = { e.seek(if (looping) e.loop?.start ?: 0.0 else 0.0) }) { Icon(Icons.Default.SkipPrevious, "Back to the start") }
                FilledIconButton(onClick = { if (playing) e.pause() else e.play() }, modifier = Modifier.size(56.dp)) {
                    Icon(if (playing) Icons.Default.Pause else Icons.Default.PlayArrow, if (playing) "Pause" else "Play")
                }
                if (full) IconButton(
                    enabled = !playing,
                    onClick = {
                        val from = e.loop?.let { l -> if (shown < l.start || shown >= l.endInclusive) l.start else shown } ?: shown
                        score.voices.getOrNull(focus)?.notes?.firstOrNull { it.midi != null && it.end > from + 1e-9 }?.midi?.let(e::sound)
                    },
                ) { Icon(Icons.Default.MusicNote, "Play my starting note") }
                FilledIconToggleButton(checked = looping, onCheckedChange = { looping = it; applyLoop() }) { Icon(Icons.Default.Repeat, "Loop") }
                if (full && clean) IconToggleButton(checked = showLayout, onCheckedChange = { showLayout = it; if (it) showMix = false }) {
                    Icon(Icons.Default.TextFields, "Music layout")
                }
                if (full) IconToggleButton(checked = showMix, onCheckedChange = { showMix = it; if (it) showLayout = false }) { Icon(Icons.Default.Tune, "Voices and sound") }
                if (playing) IconButton(onClick = { drawerOpen = !drawerOpen }) {
                    Icon(if (drawerOpen) Icons.Default.ExpandMore else Icons.Default.ExpandLess, if (drawerOpen) "Hide controls" else "More controls")
                }
            }
            if (full) {
                if (looping) {
                    val a = section.barNumber(loopBars.start.roundToInt())
                    val b = section.barNumber(loopBars.endInclusive.roundToInt() - 1)
                    Text("Loop bars $a–$b", style = MaterialTheme.typography.labelLarge)
                    RangeSlider(
                        value = loopBars,
                        onValueChange = { loopBars = it },
                        onValueChangeFinished = { applyLoop() },
                        valueRange = 0f..score.bars.toFloat(),
                        steps = (score.bars - 1).coerceAtLeast(0),
                    )
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("My part", style = MaterialTheme.typography.labelLarge, modifier = Modifier.width(72.dp))
                    PartMenu(partChoices, section.myPart, onPickPart)
                }
                if (mineIndex >= 0) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        for (m in Mix.entries) FilterChip(
                            selected = levels.indices.all { levels[it] == m.level(it, mineIndex).volume },
                            onClick = { for (i in levels.indices) setVolume(i, m.level(i, mineIndex).volume) },
                            label = { Text(m.label) },
                        )
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    // With printed tempo changes, show the speed at the current spot (the slider sets the start)
                    val shown = if (score.tempoMap.changes) bpm * score.tempoMap.factorAt(pos) else bpm.toDouble()
                    Text("Tempo ♩ = ${shown.roundToInt()}", style = MaterialTheme.typography.labelLarge, modifier = Modifier.width(120.dp))
                    Slider(value = bpm, onValueChange = { bpm = it; e.bpm = it.toDouble() }, valueRange = 40f..240f, modifier = Modifier.weight(1f))
                }
            }
        }

        // ---- How the clean score is drawn
        if (full && showLayout && clean) {
            MusicLayoutPanel(musicLayout, score.verses, hasMine = mineIndex >= 0, verseRhythm = score.hasVerseRhythm) {
                musicLayout = it
                it.save(prefs)
            }
        }

        // ---- Voices and sound
        if (full && showMix) {
            Card(Modifier.fillMaxWidth().padding(8.dp)) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Volume bars", style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f))
                        Switch(checked = volumeBars, onCheckedChange = { volumeBars = it; prefs.edit().putBoolean("mixer_bars", it).apply() })
                    }
                    if (volumeBars) Row(
                        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        score.voices.forEachIndexed { i, v ->
                            VolumeBar(
                                name = v.name, mine = i in mine, focus = i == focus,
                                value = levels[i], onChange = { setVolume(i, it) },
                            )
                        }
                    } else score.voices.forEachIndexed { i, v ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                v.name + if (i in mine) " (you)" else "",
                                modifier = Modifier.width(110.dp),
                                fontWeight = if (i == focus) FontWeight.Bold else null,
                            )
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                for (lv in Level.entries) FilterChip(
                                    selected = levels[i] == lv.volume,
                                    onClick = { setVolume(i, lv.volume) },
                                    label = { Text(lv.label) },
                                )
                            }
                        }
                    }
                    if (hasSung) {
                        Text(
                            if (hasKeyboard) "Sound of the sung parts" else "Sound",
                            style = MaterialTheme.typography.labelLarge,
                            modifier = Modifier.padding(top = 6.dp),
                        )
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            for (ins in Instrument.entries) FilterChip(
                                selected = ins == instrument,
                                onClick = { instrument = ins; e.setInstrument(ins) },
                                label = { Text(ins.label) },
                            )
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Count in one bar before playing", modifier = Modifier.weight(1f))
                        Switch(checked = countIn, onCheckedChange = { countIn = it; e.countIn = it })
                    }
                }
            }
        }
        }
    }
    }
}

@Composable
private fun ScanView(
    data: Loaded,
    score: PracticeScore,
    focus: Int,
    q: Double,
    loop: ClosedFloatingPointRange<Double>?,
    modifier: Modifier,
    onTapBar: (Double) -> Unit,
    onDragLoop: (Double, Double) -> Unit,
) {
    val image = data.image
    if (image == null) {
        Box(modifier)
        return
    }
    val small = remember(image) { Images.forDisplay(image).asImageBitmap() }
    val map = data.map
    val scroll = rememberScrollState()
    var viewport by remember { mutableIntStateOf(0) }
    var contentWidth by remember { mutableIntStateOf(1) }
    val density = LocalDensity.current
    val accent = MaterialTheme.colorScheme.primary
    val scale = if (map != null) contentWidth / map.width else 0f
    var dragFrom by remember { mutableStateOf<Offset?>(null) }
    var dragTo by remember { mutableStateOf<Offset?>(null) }

    val line = map?.lineAt(q)
    val system = line?.system
    LaunchedEffect(system, viewport, contentWidth) {
        val r = map?.systems?.get(system ?: return@LaunchedEffect) ?: return@LaunchedEffect
        val top = r.start * scale
        val height = (r.endInclusive - r.start) * scale
        val target = (top - (viewport - height) / 2f).roundToInt().coerceIn(0, scroll.maxValue)
        scroll.animateScrollTo(target)
    }

    Box(modifier.onSizeChanged { viewport = it.height }.verticalScroll(scroll)) {
        Box(Modifier.fillMaxWidth().onSizeChanged { contentWidth = it.width }) {
            Image(small, "Your music", modifier = Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
            if (map != null) {
                Canvas(
                    Modifier.matchParentSize()
                        .pointerInput(map, scale) {
                            detectTapGestures { o ->
                                if (scale > 0f) map.seekTarget(o.x / scale, o.y / scale)?.let(onTapBar)
                            }
                        }
                        .pointerInput(map, scale) {
                            // Drag sideways across bars to loop them
                            detectHorizontalDragGestures(
                                onDragStart = { o -> dragFrom = o; dragTo = o },
                                onHorizontalDrag = { change, _ -> dragTo = change.position },
                                onDragCancel = { dragFrom = null; dragTo = null },
                                onDragEnd = {
                                    val a = dragFrom
                                    val b = dragTo
                                    if (a != null && b != null && scale > 0f) {
                                        val qa = map.seekTarget(a.x / scale, a.y / scale)
                                        val qb = map.seekTarget(b.x / scale, a.y / scale)
                                        if (qa != null && qb != null) onDragLoop(qa, qb)
                                    }
                                    dragFrom = null
                                    dragTo = null
                                },
                            )
                        }
                ) {
                    // The loop, shaded on each system it covers
                    val shade = accent.copy(alpha = 0.12f)
                    if (loop != null) {
                        for ((sys, xr) in map.spans(loop.start, loop.endInclusive)) {
                            val r = map.systems[sys] ?: continue
                            val pad = with(density) { 10.dp.toPx() }
                            drawRect(
                                shade,
                                topLeft = Offset(xr.start * scale - pad, r.start * scale),
                                size = Size((xr.endInclusive - xr.start) * scale + 2 * pad, (r.endInclusive - r.start) * scale),
                            )
                        }
                    }
                    val df = dragFrom
                    val dt = dragTo
                    if (df != null && dt != null) {
                        val r = map.systems.entries.minByOrNull { (_, rr) ->
                            val y = df.y / scale
                            if (y < rr.start) rr.start - y else if (y > rr.endInclusive) y - rr.endInclusive else 0f
                        }?.value
                        if (r != null) drawRect(
                            accent.copy(alpha = 0.25f),
                            topLeft = Offset(minOf(df.x, dt.x), r.start * scale),
                            size = Size(kotlin.math.abs(dt.x - df.x), (r.endInclusive - r.start) * scale),
                        )
                    }
                    if (line != null) {
                        val r = map.systems[line.system]
                        if (r != null) {
                            val pad = with(density) { 6.dp.toPx() }
                            drawLine(
                                accent.copy(alpha = 0.55f),
                                Offset(line.x * scale, r.start * scale - pad),
                                Offset(line.x * scale, r.endInclusive * scale + pad),
                                strokeWidth = with(density) { 3.dp.toPx() },
                            )
                        }
                    }
                }
            }
        }
    }
    if (map == null) {
        Text(
            "This section was saved before the moving highlight existed. Scan it again to see where you are on the page.",
            style = MaterialTheme.typography.bodySmall,
            modifier = Modifier.padding(horizontal = 12.dp),
        )
    }
}

/**
 * One mixer fader, equalizer style: drag or tap up and down to set the voice's volume.
 * Snaps to 5% steps so the Loud/Soft/Off presets still line up with it.
 */
@Composable
private fun VolumeBar(name: String, mine: Boolean, focus: Boolean, value: Float, onChange: (Float) -> Unit) {
    val track = MaterialTheme.colorScheme.surfaceVariant
    val fill = if (mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.secondary
    val current by rememberUpdatedState(value)
    val change by rememberUpdatedState(onChange)
    fun at(y: Float, h: Int) = ((1f - y / h.coerceAtLeast(1)).coerceIn(0f, 1f) * 20f).roundToInt() / 20f
    Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.width(56.dp)) {
        Text("${(value * 100).roundToInt()}%", style = MaterialTheme.typography.labelSmall)
        Canvas(
            Modifier.padding(vertical = 4.dp).width(36.dp).height(120.dp)
                .semantics {
                    contentDescription = "$name volume"
                    progressBarRangeInfo = ProgressBarRangeInfo(current, 0f..1f, steps = 19)
                    setProgress { v -> change((v.coerceIn(0f, 1f) * 20f).roundToInt() / 20f); true }
                }
                .pointerInput(Unit) { detectTapGestures { o -> change(at(o.y, size.height)) } }
                .pointerInput(Unit) {
                    detectVerticalDragGestures { c, _ -> change(at(c.position.y, size.height)) }
                },
        ) {
            val r = CornerRadius(8.dp.toPx())
            drawRoundRect(track, cornerRadius = r)
            val h = size.height * current
            if (h > 0f) drawRoundRect(fill, topLeft = Offset(0f, size.height - h), size = Size(size.width, h), cornerRadius = r)
        }
        Text(
            name + if (mine) " (you)" else "",
            style = MaterialTheme.typography.labelMedium,
            fontWeight = if (focus) FontWeight.Bold else null,
            textAlign = TextAlign.Center,
            maxLines = 2,
        )
    }
}

private fun partLabel(code: String?): String = code?.let { Layouts.name(it) } ?: "All parts"

/** The part you're rehearsing, as a dropdown: every recognized voice, or none (all parts equal). */
@Composable
private fun PartMenu(choices: List<String>, current: String?, onPick: (String?) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        OutlinedButton(onClick = { open = true }) {
            Text(partLabel(current))
            Icon(Icons.Default.ArrowDropDown, null)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            for (c in choices + listOf<String?>(null)) DropdownMenuItem(
                text = { Text(partLabel(c), fontWeight = if (c == current) FontWeight.Bold else null) },
                onClick = { open = false; if (c != current) onPick(c) },
            )
        }
    }
}

/** Asked when a shared section is first opened: which part does this singer rehearse? */
@Composable
private fun PartDialog(choices: List<String>, current: String?, onDismiss: () -> Unit, onPick: (String?) -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Which part do you sing?") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text("Your part is played louder than the others. You can change it any time under My part.", style = MaterialTheme.typography.bodySmall)
                for (c in choices + listOf<String?>(null)) TextButton(onClick = { onPick(c) }, modifier = Modifier.fillMaxWidth()) {
                    Text(partLabel(c), fontWeight = if (c == current) FontWeight.Bold else null, modifier = Modifier.fillMaxWidth())
                }
            }
        },
        confirmButton = {},
        dismissButton = { TextButton(onClick = onDismiss) { Text("Later") } },
    )
}
