package com.cryptok.choirscanner.ui

import android.app.Application
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Rect
import android.net.Uri
import android.widget.Toast
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.cryptok.choirscanner.data.Images
import com.cryptok.choirscanner.data.Incoming
import com.cryptok.choirscanner.data.Layouts
import com.cryptok.choirscanner.data.BarFlags
import com.cryptok.choirscanner.data.LabelFixes
import com.cryptok.choirscanner.data.SavedReading
import com.cryptok.choirscanner.data.Section
import com.cryptok.choirscanner.data.SectionBundle
import com.cryptok.choirscanner.data.SectionStore
import com.cryptok.choirscanner.data.SongTitle
import com.cryptok.choirscanner.data.StaffLayout
import com.cryptok.choirscanner.data.StaffMap
import com.cryptok.choirscanner.ml.LabelCheck
import com.cryptok.choirscanner.ml.Memory
import com.cryptok.choirscanner.ml.ModelManager
import com.cryptok.choirscanner.ml.OrtBridge
import com.cryptok.choirscanner.ml.Network
import com.cryptok.choirscanner.ml.PagePiece
import com.cryptok.choirscanner.ml.PageProgress
import com.cryptok.choirscanner.ml.RecognitionException
import com.cryptok.choirscanner.ml.RecognitionResult
import com.cryptok.choirscanner.ml.Recognizer
import com.cryptok.choirscanner.work.BackgroundWork
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.text.DateFormat
import java.util.Date

/** Most bars in one practice section; 0 means no limit (Kevin turned the 8-bar cap off for now). */
const val MAX_BARS = 0

/** Width PDF pages are drawn at when the whole score is read (about 200 dpi; homr reads at 1920). */
const val WHOLE_PAGE_WIDTH = 1700

/** Folder inside a saved section where its music is read again while its staff labels are fixed. */
private const val REDO = "redo"

/** Width the first page is drawn at to read the song's title (titles are big). */
private const val TITLE_PAGE_WIDTH = 1600

/** How long the review screen waits for the song's name before using a dated one. */
private const val SONG_WAIT_MS = 5_000L

/** Most pages read at once as a whole score (memory and time grow with every page). */
const val MAX_WHOLE_PAGES = 24

fun barLimit(total: Int): Int = if (MAX_BARS > 0) minOf(MAX_BARS, total) else total

sealed interface Screen {
    data object Home : Screen
    data class PdfPages(val uri: Uri, val pageCount: Int) : Screen
    /** The section goes on past this page: where is the rest (another photo, or a PDF)? */
    data object NextPage : Screen
    data object Crop : Screen
    data object Layout : Screen
    /**
     * The one-time model download. [askMobileData] = waiting for a yes before using mobile data
     * (download not started); [error] = it stopped, with Try again.
     */
    data class Download(
        val text: String,
        val fraction: Float,
        val error: String? = null,
        val askMobileData: Boolean = false,
    ) : Screen
    data class Processing(val stage: String, val fraction: Float) : Screen
    data class Review(val result: RecognitionResult) : Screen
    data class Saved(val section: Section) : Screen
    data class Player(val section: Section) : Screen
    /** Tap-to-fix for a saved section; [back] is where the back arrow goes. */
    data class CheckBars(val section: Section, val back: Screen) : Screen
    data class Failed(val message: String, val detail: String?) : Screen
    data object About : Screen
}

/** Holds the flow: pick a page, highlight a section, say how the staves are laid out, recognize, choose bars, save. */
class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val ctx: Context get() = getApplication()
    private val prefs = app.getSharedPreferences("choirscan", Context.MODE_PRIVATE)
    val store = SectionStore(app)
    private val models = ModelManager(app)
    /** Yes to the model download on mobile data, for this run of the app. */
    private var mobileDataOk = false
    @Volatile private var downloadCancelled = false
    private val recognizer = Recognizer(models)

    private val _screen = MutableStateFlow<Screen>(Screen.Home)
    val screen: StateFlow<Screen> = _screen

    private val _sections = MutableStateFlow(store.list())
    val sections: StateFlow<List<Section>> = _sections

    private val _busy = MutableStateFlow(false)
    val busy: StateFlow<Boolean> = _busy

    /** The whole page the user is highlighting on, at import resolution. */
    var page: Bitmap? = null
        private set

    /** The highlighted section. */
    var cropped: Bitmap? = null
        private set

    var layout: StaffLayout = Layouts.byId(prefs.getString("layout", null))
        ?: prefs.getString("customLayout", null)?.let { Layouts.parseCustom(it) }
        ?: Layouts.presets[0]
        private set

    var myPart: String? = prefs.getString("myPart", null)
        private set

    /** Full-size width of the highlighted section (crop.png); [cropped] may be a smaller copy. */
    var cropWidth: Int = 0
        private set

    /**
     * Pages of the section highlighted so far, before the one on screen: a section can run
     * over several pages (or photos), each highlighted separately and joined for reading.
     */
    private val pieces = ArrayList<Piece>()
    val pagesBefore: Int get() = pieces.size

    /** Where the page on screen came from, so a section can go on to the next PDF page. */
    var source: Source? = null
        private set

    /**
     * Highlight a section on one page (then "Next page +") instead of reading whole pages. Whole
     * pages, several at once, are the usual case; this is the switch on Home for the other.
     */
    var highlight by mutableStateOf(false)

    /** The whole PDF was read, nothing highlighted (so "highlight again" doesn't apply). */
    var wholeScore = false
        private set

    /** The pages of a joined section and where each went in crop.png; null for one crop. */
    private var placedPages: List<PagePiece>? = null

    /** The page being worked on and what's on it, for the progress screen. */
    private val _pageView = MutableStateFlow<Pair<Int, PageProgress>?>(null)
    val pageView: StateFlow<Pair<Int, PageProgress>?> = _pageView

    /** How far each page of the section has got, for the progress screen. */
    private val _pageStatus = MutableStateFlow<List<PageStatus>>(emptyList())
    val pageStatus: StateFlow<List<PageStatus>> = _pageStatus

    /** Image file of page [index] as the progress screen shows it (the crop itself for one page). */
    fun progressImage(index: Int): File? =
        placedPages?.getOrNull(index)?.file ?: workDir?.let { File(it, "crop.png") }?.takeIf { index == 0 }

    private fun onPage(index: Int, p: PageProgress) {
        _pageView.value = index to p
        val list = _pageStatus.value.toMutableList()
        while (list.size <= index) list.add(PageStatus.Waiting)
        list[index] = when {
            p.skipped -> PageStatus.NoMusic
            p.working -> PageStatus.Working
            else -> PageStatus.Found(p.systems.size)
        }
        _pageStatus.value = list
    }

    private fun resetPageProgress(pages: Int) {
        _pageView.value = null
        _pageStatus.value = List(pages) { PageStatus.Waiting }
    }

    /** OCR words of crop.png, read once per section and used to find staves and lyrics. */
    private var words: String? = null

    /** The song's name, worked out in the background from the section's first page (see [guessSong]). */
    private var songGuess: Deferred<String?>? = null

    /** The song's name once [songGuess] is done; the default name of the section. */
    private var song: String? = null

    /** Who sings on each staff of each system of the current crop, once its staves are found. */
    var staffMap: StaffMap? = null
        private set

    /** The staff map as the app first guessed it, before any fixes: kept with the section (see [LabelFixes]). */
    private var guessMap: StaffMap? = null

    /** Runs once the models are there (after a first download, or a retry). */
    private var pending: (suspend () -> Unit)? = null

    private var workDir: File? = null

    /**
     * A saved section whose staff labels are being fixed. Its folder is the work folder, and
     * the music is read again into [REDO] inside it, so nothing changes until it's saved again.
     */
    var editing: Section? = null
        private set

    /** "Highlight again" makes sense for a section highlighted just now, not the whole score or a saved one. */
    val canHighlightAgain: Boolean get() = !wholeScore && editing == null

    fun go(screen: Screen) {
        _screen.value = screen
    }

    fun home() {
        page = null
        cropped = null
        resetSection()
        _sections.value = store.list()
        _screen.value = Screen.Home
    }

    private fun resetSection() {
        if (editing != null) {
            // The work folder is the saved section's own: let go of it, never delete it
            editing = null
            workDir = null
        }
        pieces.clear()
        source = null
        wholeScore = false
        words = null
        lastAdded = false
        placedPages = null
        guessMap = null
        songGuess?.cancel()
        songGuess = null
        song = null
        resetPageProgress(0)
    }

    fun openImage(uri: Uri) = load(Source(uri, null, 0)) { Images.loadUri(ctx, uri) }

    fun openPdf(picked: Uri) {
        viewModelScope.launch {
            _busy.value = true
            try {
                // Work from a copy in the app, so the PDF can still be read after the picker's permission ends
                val uri = withContext(Dispatchers.IO) { Uri.fromFile(Incoming.copyIn(ctx, picked, "application/pdf").first) }
                val count = withContext(Dispatchers.IO) { Images.pdfPageCount(ctx, uri) }
                if (count == 1) {
                    if (highlight || pieces.isNotEmpty()) openPdfPage(uri, 0) else openPdfPages(uri, listOf(0), 1)
                } else {
                    _screen.value = Screen.PdfPages(uri, count)
                }
            } catch (e: Exception) {
                fail("Couldn't open that PDF", e)
            } finally {
                _busy.value = false
            }
        }
    }

    fun openPdfPage(uri: Uri, index: Int) {
        viewModelScope.launch {
            _busy.value = true
            val count = try {
                withContext(Dispatchers.IO) { Images.pdfPageCount(ctx, uri) }
            } catch (e: Exception) {
                0
            } finally {
                _busy.value = false
            }
            load(Source(uri, index, count)) { Images.renderPdfPage(ctx, uri, index) }
        }
    }

    /** Back to the PDF's pages, to continue the section on another page than the next. */
    fun choosePdfPage() {
        val s = source ?: return
        if (s.pdfPage != null) _screen.value = Screen.PdfPages(s.uri, s.pageCount)
    }

    /** A PDF or photo from another app ("Open with" / share): copy it in, then open it like one picked here. */
    fun openShared(uri: Uri, type: String?) {
        if (_screen.value is Screen.Processing || _busy.value) {
            Toast.makeText(ctx, "Still busy with the last one. Share it again when it's done.", Toast.LENGTH_LONG).show()
            return
        }
        viewModelScope.launch {
            _busy.value = true
            val copied = try {
                withContext(Dispatchers.IO) { Incoming.copyIn(ctx, uri, type) }
            } catch (e: Exception) {
                fail("Couldn't open that file", e)
                return@launch
            } finally {
                _busy.value = false
            }
            workDir?.deleteRecursively()
            workDir = null
            home()
            val (file, kind) = copied
            when (kind) {
                Incoming.Kind.PDF -> openPdf(Uri.fromFile(file))
                Incoming.Kind.BUNDLE -> openBundle(file)
                else -> if (highlight) openImage(Uri.fromFile(file)) else readPhotos(listOf(Uri.fromFile(file)))
            }
        }
    }

    /** A practice section someone shared (.choirscan): add it to the saved sections and open it in the player. */
    private suspend fun openBundle(file: File) {
        _busy.value = true
        try {
            val section = withContext(Dispatchers.IO) {
                try {
                    file.inputStream().use { store.import(it) }
                } finally {
                    file.delete() // the section has its own copy now
                }
            }
            _sections.value = store.list()
            _screen.value = Screen.Player(section)
        } catch (e: Exception) {
            if (e is SectionBundle.BadBundle) _screen.value = Screen.Failed(e.message ?: "That isn't a Choir Scan file", null)
            else fail("Couldn't open that Choir Scan file", e)
        } finally {
            _busy.value = false
        }
    }

    /** Packs [section] into a .choirscan file to share with the choir (see [SectionBundle]). */
    suspend fun exportSection(section: Section): File = withContext(Dispatchers.IO) {
        store.export(section, File(ctx.cacheDir, "shared"))
    }

    /** Bars the user said none of the readings was right, packed as test cases (see [BarFlags]). */
    suspend fun exportBarFlags(section: Section): File = withContext(Dispatchers.IO) {
        BarFlags.pack(section.dir, File(ctx.cacheDir, "shared"), section.title, section.startBar)
    }

    /** The section's staff-label fixes packed as a test case for part detection (see [LabelFixes]). */
    suspend fun exportLabelFixes(section: Section): File = withContext(Dispatchers.IO) {
        LabelFixes.pack(section.dir, File(ctx.cacheDir, "shared"), section.title)
    }

    /**
     * Changes "my part" of a saved section, from the player. Each singer of a shared
     * section picks theirs; it's remembered for that section only.
     */
    fun setMyPart(section: Section, part: String?): Section {
        val updated = section.copy(myPart = part, askPart = false)
        store.save(updated)
        _sections.value = store.list()
        val now = _screen.value
        if (now is Screen.Player && now.section.id == section.id) _screen.value = Screen.Player(updated)
        return updated
    }

    suspend fun pdfThumbnail(uri: Uri, index: Int): Bitmap = withContext(Dispatchers.IO) {
        Images.renderPdfPage(ctx, uri, index, width = 360)
    }

    private fun load(from: Source, block: () -> Bitmap) {
        viewModelScope.launch {
            _busy.value = true
            try {
                page = withContext(Dispatchers.IO) { block() }
                source = from
                if (pieces.isEmpty()) guessSong(from, page)
                _screen.value = Screen.Crop
            } catch (e: Exception) {
                fail("Couldn't open that file", e)
            } finally {
                _busy.value = false
            }
        }
    }

    /**
     * The section goes on past this page: keeps what's highlighted ([rect], in the page
     * bitmap's pixels) and moves on to the next PDF page, or asks where the rest is.
     */
    fun addPage(rect: Rect) {
        val p = page ?: return
        val from = source ?: return
        viewModelScope.launch {
            _busy.value = true
            try {
                pieces.add(savePiece(Images.crop(p, rect), from))
            } catch (e: Exception) {
                fail("Couldn't keep that page", e)
                return@launch
            } finally {
                _busy.value = false
            }
            val next = from.pdfPage?.plus(1)
            if (next != null && next < from.pageCount) {
                openPdfPage(from.uri, next)
            } else {
                page = null
                _screen.value = Screen.NextPage
            }
        }
    }

    /** Back from the highlight screen: to the previous page of the section, or out. */
    fun backFromCrop() {
        val last = pieces.removeLastOrNull()
        if (last == null) {
            discard()
            return
        }
        last.file.delete()
        val pdfPage = last.source.pdfPage
        if (pdfPage != null) openPdfPage(last.source.uri, pdfPage) else openImage(last.source.uri)
    }

    /** Back from the PDF's pages: to the page being highlighted, or a step back in the section. */
    fun backFromPdfPages() {
        when {
            page != null -> _screen.value = Screen.Crop
            pieces.isNotEmpty() -> _screen.value = Screen.NextPage
            else -> home()
        }
    }

    /** Back from "where is the rest": to the last page highlighted, to change it. */
    fun backFromNextPage() = backFromCrop()

    /** [rect] is in the page bitmap's pixels. The section ends here; read it. */
    fun setCrop(rect: Rect) {
        val p = page ?: return
        val from = source ?: return
        staffMap = null
        words = null
        lastAdded = false
        if (pieces.isEmpty()) {
            placedPages = null
            cropped = Images.crop(p, rect)
            cropWidth = cropped!!.width
            withModels("Finding the staves failed") { runDetection() }
            return
        }
        viewModelScope.launch {
            _busy.value = true
            try {
                pieces.add(savePiece(Images.crop(p, rect), from))
                lastAdded = true
            } catch (e: Exception) {
                fail("Couldn't keep that page", e)
                return@launch
            } finally {
                _busy.value = false
            }
            withModels("Joining the pages failed") { joinPieces(); runDetection() }
        }
    }

    /** setCrop() added the page on screen to [pieces]; highlighting again takes it back out. */
    private var lastAdded = false

    /** Back to the highlight screen from review or a failure, for the page on screen. */
    fun highlightAgain() {
        if (lastAdded) pieces.removeLastOrNull()?.file?.delete()
        lastAdded = false
        _screen.value = Screen.Crop
    }

    /** Reads every page of the PDF as one section; the bars to practice are chosen after. */
    fun openWholePdf(uri: Uri, count: Int) = openPdfPages(uri, (0 until count).toList(), count)

    /**
     * Reads the chosen pages of the PDF (e.g. one song out of a songbook) as one section, in page
     * order; the bars to practice are chosen after, as for the whole score.
     */
    fun openPdfPages(uri: Uri, chosen: List<Int>, count: Int) {
        val pages = chosen.filter { it in 0 until count }.distinct().sorted()
        if (pages.isEmpty()) return
        if (pages.size > MAX_WHOLE_PAGES) {
            val what = if (pages.size == count) "The whole score is $count pages" else "That's ${pages.size} pages"
            _screen.value = Screen.Failed(
                "$what; Choir Scan reads up to $MAX_WHOLE_PAGES at once. Pick fewer pages, or highlight a section (it can run over several pages).",
                null,
            )
            return
        }
        readWholePages(pages.map { Source(uri, it, count) })
    }

    /**
     * Reads photos (pages scanned with the camera one after another, or picked in the gallery)
     * whole, in order, as one section; the bars to practice are chosen after, as for a PDF.
     */
    fun readPhotos(uris: List<Uri>) {
        if (uris.isEmpty()) return
        if (uris.size > MAX_WHOLE_PAGES) {
            _screen.value = Screen.Failed("That's ${uris.size} pages; Choir Scan reads up to $MAX_WHOLE_PAGES at once. Scan fewer pages.", null)
            return
        }
        // Each photo is saved as a page of the section as soon as it's opened, so the scanner's
        // or gallery's own copy is only needed until then
        readWholePages(uris.map { Source(it, null, 0) })
    }

    /** Reads [pages] (PDF pages or photos) whole, as one section. */
    private fun readWholePages(pages: List<Source>) {
        workDir?.deleteRecursively()
        workDir = null
        resetSection()
        page = null
        wholeScore = true
        pages.first().let { if (it.pdfPage != null) guessSong(it.copy(pdfPage = 0), null) }
        withModels("Reading the score failed") {
            pages.forEachIndexed { n, src ->
                val label = src.pdfPage?.let { "Opening page ${it + 1} (${n + 1} of ${pages.size})" } ?: "Opening page ${n + 1} of ${pages.size}"
                _screen.value = Screen.Processing(label, n.toFloat() / pages.size * 0.1f)
                val bmp = withContext(Dispatchers.IO) {
                    val i = src.pdfPage
                    if (i != null) Images.renderPdfPage(ctx, src.uri, i, width = WHOLE_PAGE_WIDTH) else Images.loadUri(ctx, src.uri)
                }
                pieces.add(savePiece(bmp, src))
                // A photo's song title is read from the first page itself, which then stays in use
                if (n == 0 && src.pdfPage == null) guessSong(src, bmp) else bmp.recycle()
            }
            joinPieces()
            runDetection()
        }
    }

    /**
     * Whole pages didn't work out (e.g. no staves found on a busy photo): highlight a section on
     * the first page instead, with "Next page +" for the rest.
     */
    fun highlightInstead() {
        val first = pieces.firstOrNull()?.source ?: return discard()
        workDir?.deleteRecursively()
        workDir = null
        resetSection()
        highlight = true
        if (first.pdfPage != null) openPdfPage(first.uri, first.pdfPage) else openImage(first.uri)
    }

    /** The PDF pages (counted from 1) read into this section, in order; empty if any piece was a photo. */
    val pdfPagesRead: List<Int>
        get() = pieces.map { it.source.pdfPage?.plus(1) ?: return emptyList() }

    /** The number to show for the section's [index]th page piece: its PDF page if it came from one. */
    fun pageNumber(index: Int): Int =
        if (wholeScore) pieces.getOrNull(index)?.source?.pdfPage?.plus(1) ?: (index + 1) else index + 1

    private suspend fun savePiece(bmp: Bitmap, from: Source): Piece {
        val dir = workDir ?: store.newDir().also { workDir = it }
        val file = File(dir, "page${pieces.size + 1}.png")
        withContext(Dispatchers.IO) { Images.savePng(bmp, file) }
        return Piece(file, from)
    }

    /** Joins [pieces] into crop.png and reads their words, page by page. */
    private suspend fun joinPieces() {
        val dir = workDir ?: return
        _screen.value = Screen.Processing(if (pieces.size == 1) "Preparing the page" else "Joining ${pieces.size} pages", 0.1f)
        val image = File(dir, "crop.png")
        val placed = recognizer.stitch(pieces.map { it.file }, image)
        placedPages = pieces.zip(placed) { p, at -> PagePiece(p.file, at) }
        cropWidth = Images.size(image).first
        cropped = withContext(Dispatchers.IO) { Images.loadForDisplay(image) }
        _screen.value = Screen.Processing("Reading the text", 0.15f)
        words = recognizer.readWords(pieces.map { it.file }, placed)
    }

    /** Back from the staff map to the crop: the staves are found again for the next crop. */
    fun backToCrop() {
        staffMap = null
        if (wholeScore || editing != null) discard() else highlightAgain()
    }

    /**
     * Opens the staff map of a saved section again, to fix who sings on each staff and read the
     * music again. Sections saved before the map was kept have their staves found again.
     */
    fun fixStaffLabels(section: Section) {
        home()
        editing = section
        workDir = section.dir
        section.myPart?.let { myPart = it }
        _screen.value = Screen.Processing("Opening ${section.title}", 0f)
        viewModelScope.launch {
            try {
                val dir = section.dir
                val saved = withContext(Dispatchers.IO) {
                    cropWidth = Images.size(section.crop).first
                    cropped = Images.loadForDisplay(section.crop)
                    words = SavedReading.words(dir)
                    placedPages = SavedReading.pages(dir)
                    SavedReading.map(dir)
                }
                if (cropped == null) throw IllegalStateException("The section's image is missing")
                if (saved != null) {
                    staffMap = saved
                    _screen.value = Screen.Layout
                } else {
                    withModels("No staves were found") { runDetection() }
                }
            } catch (e: Exception) {
                fail("Couldn't open the section", e)
            }
        }
    }

    /** The user checked who sings on each staff; read the notes. */
    fun confirmStaffMap(map: StaffMap, part: String?) {
        staffMap = map
        myPart = part
        val common = map.mostCommon
        val text = common.joinToString(" / ") { StaffMap.format(it) }
        val preset = Layouts.presets.firstOrNull { it.staves == common }
        layout = preset ?: StaffLayout("custom", "Custom", text, common)
        prefs.edit().apply {
            putString("layout", layout.id)
            if (preset == null) putString("customLayout", text)
            putString("myPart", part)
        }.apply()
        withModels("Recognition failed") { runRecognition() }
    }

    /** From the review: back to the staff map, to change labels and read the notes again. */
    fun reviewStaffMap() {
        if (staffMap != null) _screen.value = Screen.Layout
    }

    /** From the review: takes the suggested labels for staves whose notes didn't fit theirs, and reads again. */
    fun applyLabelChecks(checks: List<LabelCheck>) {
        var map = staffMap ?: return
        for (c in checks) {
            if (c.system in map.labels.indices && c.line in map.labels[c.system].indices && map.labels[c.system][c.line] == c.label) {
                map = map.withLabel(c.system, c.line, c.suggest, everywhere = false)
            }
        }
        confirmStaffMap(map, myPart)
    }

    /**
     * Picks "my part" for the section being reviewed, e.g. Tenor 2 after the tenor line split.
     * Not remembered as the default, which stays the voice chosen on the layout screen.
     */
    fun pickPartForSection(code: String) {
        myPart = code
    }

    private fun withModels(failure: String, block: suspend () -> Unit) {
        pending = block
        viewModelScope.launch {
            val watch = keepGoingInBackground()
            OrtBridge.hold()
            try {
                if (withContext(Dispatchers.Default) { models.missing() }.isNotEmpty()) {
                    downloadModels()
                    if (_screen.value is Screen.Download || downloadCancelled) return@launch
                }
                pending = null
                block()
            } catch (e: Exception) {
                fail(failure, e)
            } finally {
                OrtBridge.letGo()
                watch.cancel()
                finishedInBackground()
                // On phones with little memory, don't keep ~1 GB of models and buffers loaded
                // while the user saves and practices; the next read loads them again
                if (Memory.isLow(ctx)) withContext(Dispatchers.Default) { Memory.freeModels() }
            }
        }
    }

    /**
     * Keeps the work going when the app is left or the screen turns off (a foreground service
     * with a progress notification, see [BackgroundWork]); the notification follows the
     * progress screen. Returns the job that follows it.
     */
    private fun keepGoingInBackground(): Job {
        BackgroundWork.start(ctx, progressOf(_screen.value) ?: BackgroundWork.Progress("Starting", 0f))
        return viewModelScope.launch {
            _screen.collect { s -> progressOf(s)?.let { BackgroundWork.update(it) } }
        }
    }

    private fun progressOf(s: Screen): BackgroundWork.Progress? = when (s) {
        is Screen.Processing -> {
            val pages = _pageStatus.value.size
            val at = _pageView.value?.first
            val page = if (pages > 1 && at != null) " (page ${pageNumber(at)}, ${at + 1} of $pages)" else ""
            BackgroundWork.Progress(s.stage + page, s.fraction)
        }
        is Screen.Download ->
            if (s.error == null && !s.askMobileData) BackgroundWork.Progress(s.text, s.fraction, "Downloading the music reader") else null
        else -> null
    }

    /** The work ended: if the app is out of sight, a notification says what's next. */
    private fun finishedInBackground() {
        val (title, text) = when (val s = _screen.value) {
            Screen.Layout -> "Staves found" to "Tap to check who sings on each staff, then the notes are read."
            is Screen.Review -> "Music read" to "${s.result.measures} bars. Tap to choose the bars to practice and save."
            is Screen.Failed -> "Couldn't read the music" to s.message
            is Screen.Download -> when {
                s.askMobileData -> "Download on mobile data?" to "Tap to choose: download now, or wait for Wi-Fi."
                s.error != null -> "The download didn't finish" to "Tap to try again. It picks up where it stopped."
                else -> null to null
            }
            else -> null to null
        }
        BackgroundWork.finish(ctx, title, text)
    }

    fun retryDownload() {
        pending?.let { withModels("Something went wrong", it) }
    }

    /** The user said yes to downloading the models on mobile data (asked again next app start). */
    fun downloadOnMobileData() {
        mobileDataOk = true
        retryDownload()
    }

    /** Keeps the scan on the download screen until the user is on Wi-Fi and taps Try again. */
    fun waitForWifi() {
        _screen.value = Screen.Download("Connect to Wi-Fi, then tap Try again. Your pages stay here.", 0f, "Waiting for Wi-Fi")
    }

    /** Stops the model download (what arrived is kept for next time) and leaves this section. */
    fun cancelDownload() {
        downloadCancelled = true
        models.cancel()
        discard()
    }

    /** crop.png of the section: written here for one page, already joined for several. */
    private suspend fun cropFile(): File? {
        val dir = workDir ?: store.newDir().also { workDir = it }
        val image = File(dir, "crop.png")
        if (pieces.isEmpty() && editing == null) {
            val crop = cropped ?: return null
            withContext(Dispatchers.IO) { Images.savePng(crop, image) }
        }
        return image
    }

    /** OCR words of the section, read once. */
    private suspend fun sectionWords(): String {
        words?.let { return it }
        // A saved section's [cropped] may be a smaller copy: read the words on the full image
        val bmp = (if (editing != null) withContext(Dispatchers.IO) { editing?.crop?.let { Images.loadFile(it) } } else null)
            ?: cropped ?: return "[]"
        return recognizer.readWords(bmp).also { words = it }
    }

    private suspend fun runDetection() {
        _screen.value = Screen.Processing("Finding the staves", 0f)
        val image = cropFile() ?: return
        try {
            if (words == null) _screen.value = Screen.Processing("Reading the text", 0.02f)
            val text = sectionWords()
            resetPageProgress(placedPages?.size ?: 1)
            staffMap = recognizer.detect(image, text, layout.staves, placedPages, ::onPage) { stage, f ->
                _screen.value = Screen.Processing(stage, f.toFloat())
            }
            guessMap = staffMap
            _screen.value = Screen.Layout
        } catch (e: RecognitionException) {
            fail("No staves were found", e, e.trace)
        }
    }

    private suspend fun downloadModels() {
        downloadCancelled = false
        val todo = withContext(Dispatchers.IO) { models.missing() }
        val mb = withContext(Dispatchers.IO) { models.missingBytes(todo) }.let { if (it > 0) (it + 999_999) / 1_000_000 else 160 }
        when (Network.kind(ctx)) {
            Network.Kind.None -> {
                _screen.value = Screen.Download(
                    "No internet connection. Connect to Wi-Fi (about $mb MB to download), then try again.", 0f, "Offline",
                )
                return
            }
            Network.Kind.Metered -> if (!mobileDataOk) {
                _screen.value = Screen.Download(
                    "You're on mobile data or a metered network. The download is about $mb MB, once. " +
                        "Download now, or connect to Wi-Fi first?",
                    0f, askMobileData = true,
                )
                return
            }
            Network.Kind.Unmetered -> Unit
        }
        _screen.value = Screen.Download("Downloading the music reader (once, about $mb MB)…", 0f)
        try {
            models.download { i, n, done, total ->
                val f = if (total > 0) done.toFloat() / total else 0f
                _screen.value = Screen.Download(
                    "Downloading the music reader: ${done / 1_000_000} of ${total / 1_000_000} MB (file ${i + 1} of $n)",
                    f,
                )
            }
            _screen.value = Screen.Processing("Starting", 0f)
        } catch (e: Exception) {
            if (downloadCancelled) return
            _screen.value = Screen.Download(
                "The download didn't finish. Check the connection and try again; it picks up where it stopped.", 0f,
                e.message ?: e.javaClass.simpleName,
            )
        }
    }

    private suspend fun runRecognition() {
        val map = staffMap ?: return
        _screen.value = Screen.Processing("Preparing the image", 0f)
        val dir = workDir ?: return
        val image = File(dir, "crop.png")
        try {
            val text = sectionWords()
            _pageView.value = null
            val out = if (editing != null) File(dir, REDO).apply { deleteRecursively(); mkdirs() } else dir
            val result = recognizer.recognize(image, text, map, out, placedPages, ::onPage) { stage, f ->
                _screen.value = Screen.Processing(stage, f.toFloat())
            }
            song = songGuess?.let { withTimeoutOrNull(SONG_WAIT_MS) { it.await() } }
            _screen.value = Screen.Review(result)
        } catch (e: RecognitionException) {
            fail("The music couldn't be read", e, e.trace)
        }
    }

    /** Saves bars [start, start+count) as the practice section. */
    fun save(result: RecognitionResult, start: Int, count: Int, title: String) {
        val dir = workDir ?: return
        val fixing = editing
        viewModelScope.launch {
            _busy.value = true
            try {
                withContext(Dispatchers.IO) {
                    if (fixing != null) {
                        // The new reading replaces the old one; notes fixed by hand went with it
                        File(dir, REDO).listFiles().orEmpty().forEach { f ->
                            val to = File(dir, f.name)
                            to.delete()
                            if (!f.renameTo(to)) f.copyTo(to, overwrite = true)
                        }
                        File(dir, REDO).deleteRecursively()
                        File(dir, "practice.scan.musicxml").delete()
                        File(dir, "positions.scan.json").delete()
                        File(dir, "checks.json").delete() // bars checked against the old reading
                    }
                    recognizer.trim(File(dir, "full.musicxml"), start, count, File(dir, "practice.musicxml"))
                    // Kept so the staff labels can be fixed later without highlighting again
                    SavedReading.save(dir, staffMap, words, placedPages, guessMap)
                }
                val section = Section(
                    id = dir.name,
                    title = title.ifBlank { fixing?.title ?: defaultTitle() },
                    created = fixing?.created ?: System.currentTimeMillis(),
                    layoutLabel = staffMap?.label ?: layout.label,
                    staves = staffMap?.mostCommon ?: layout.staves,
                    myPart = myPart,
                    totalBars = result.measures,
                    startBar = start,
                    barCount = count,
                    dir = dir,
                    pages = fixing?.pages ?: pieces.size.coerceAtLeast(1),
                    askPart = fixing?.askPart ?: false,
                    imported = fixing?.imported ?: false,
                    shareId = fixing?.shareId,
                    song = song ?: fixing?.song,
                    firstBar = result.firstBar,
                )
                store.save(section)
                resetSection()
                workDir = null
                _sections.value = store.list()
                _screen.value = Screen.Saved(section)
            } catch (e: Exception) {
                fail("Couldn't save the section", e)
            } finally {
                _busy.value = false
            }
        }
    }

    /**
     * Starts working out the song's name for a new section, from the title printed on the
     * first page of the PDF (or on the photo) or else from the file's name. [shown] is the
     * page on screen, when it's the one to read.
     */
    private fun guessSong(from: Source, shown: Bitmap?) {
        if (songGuess != null) return
        songGuess = viewModelScope.async {
            try {
                val name = withContext(Dispatchers.IO) { Incoming.nameOf(ctx, from.uri) }
                val firstPage = when {
                    from.pdfPage != null -> withContext(Dispatchers.IO) { Images.renderPdfPage(ctx, from.uri, 0, width = TITLE_PAGE_WIDTH) }
                    else -> shown
                }
                if (firstPage == null) return@async SongTitle.fromFileName(name)
                try {
                    val words = runCatching { recognizer.readWords(firstPage) }.getOrNull()
                    SongTitle.guess(words, firstPage.width, firstPage.height, name)
                } finally {
                    if (firstPage !== shown) firstPage.recycle()
                }
            } catch (e: Exception) {
                null
            }
        }
    }

    /** The section's name to start with: the song's, if it was found. */
    fun defaultTitle(): String = song ?: "Section, " + DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT).format(Date())

    fun delete(section: Section) {
        store.delete(section)
        home()
    }

    /** Leaves the current flow, removing unsaved work. */
    fun discard() {
        val fixing = editing
        if (fixing != null) {
            // Leave the saved section as it was
            File(fixing.dir, REDO).deleteRecursively()
            home()
            _screen.value = Screen.Saved(fixing)
            return
        }
        workDir?.deleteRecursively()
        workDir = null
        home()
    }

    /** How far a page of the section has got while it's read. */
    sealed interface PageStatus {
        data object Waiting : PageStatus
        data object Working : PageStatus
        data object NoMusic : PageStatus
        data class Found(val systems: Int) : PageStatus
    }

    /** Where a page came from: an image, or page [pdfPage] of [pageCount] of a PDF. */
    data class Source(val uri: Uri, val pdfPage: Int?, val pageCount: Int)

    /** One highlighted page of a section, saved in the work folder. */
    private data class Piece(val file: File, val source: Source)

    private fun fail(message: String, e: Exception, detail: String? = null) {
        _screen.value = Screen.Failed("$message: ${e.message ?: e.javaClass.simpleName}", detail ?: e.stackTraceToString())
    }
}
