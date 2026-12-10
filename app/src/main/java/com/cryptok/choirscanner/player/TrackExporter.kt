package com.cryptok.choirscanner.player

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import java.io.File

/** Makes an exported practice track file in the cache, ready for the share sheet. */
object TrackExporter {
    private const val RATE = 44100

    /** The folder exported tracks go in (under the FileProvider's "shared/" path); emptied before each export. */
    fun dir(context: Context) = File(context.cacheDir, "shared/tracks")

    suspend fun export(
        context: Context,
        practiceXml: File,
        score: PracticeScore,
        settings: TrackSettings,
        format: ExportFormat,
        fileName: String,
        title: String,
        progress: (Float) -> Unit,
    ): File = withContext(Dispatchers.Default) {
        val dir = dir(context)
        dir.mkdirs()
        dir.listFiles()?.forEach { it.delete() }
        val file = File(dir, fileName)
        try {
            when (format) {
                ExportFormat.MusicXml -> practiceXml.copyTo(file, overwrite = true)
                ExportFormat.Midi -> file.outputStream().use { MidiWriter.write(score, settings, title, it) }
                else -> {
                    val bytes = context.assets.open("soundfont/instruments.sf2").use { it.readBytes() }
                    val synth = Tsf.nativeLoad(bytes, RATE)
                    require(synth != 0L) { "Couldn't load the instrument sounds" }
                    try {
                        val sink = when (format) {
                            ExportFormat.Mp3 -> Mp3Writer(file, RATE)
                            ExportFormat.M4a -> M4aWriter(file, RATE)
                            else -> WavWriter(file, RATE)
                        }
                        val ctx = this@withContext.coroutineContext
                        try {
                            TrackRenderer(score, settings, RATE).render(TsfOut(synth), sink, progress) { ctx.ensureActive() }
                        } finally {
                            sink.close()
                        }
                    } finally {
                        Tsf.nativeClose(synth)
                    }
                }
            }
            file
        } catch (t: Throwable) {
            file.delete()
            throw t
        }
    }
}
