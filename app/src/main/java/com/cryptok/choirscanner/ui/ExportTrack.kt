package com.cryptok.choirscanner.ui

import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.cryptok.choirscanner.player.ExportFormat
import com.cryptok.choirscanner.player.TrackExporter
import com.cryptok.choirscanner.player.TrackSettings
import com.cryptok.choirscanner.player.PracticeScore
import com.cryptok.choirscanner.player.trackFileName
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.io.File
import kotlin.math.roundToInt

private const val PREF_FORMAT = "export_format"

/**
 * "Export practice track": saves what the player plays now (mix, sound, tempo, count-in and,
 * if one is set, the loop) as MP3, M4A, WAV, MIDI or MusicXML and opens the share sheet,
 * e.g. to send it to an iPad and link it to the score in forScore. The last format is remembered.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ExportTrackDialog(
    practiceXml: File,
    score: PracticeScore,
    title: String,
    /** The player's settings, for the whole section; [loopRange] narrows them when "Only the looped bars" is on. */
    settings: TrackSettings,
    mixLabel: String?,
    sound: String,
    /** The looped bars as quarters and their printed numbers ("5-12"), or null when not looping. */
    loopRange: ClosedFloatingPointRange<Double>?,
    loopBars: String?,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("choirscan", Context.MODE_PRIVATE) }
    var format by remember { mutableStateOf(ExportFormat.fromName(prefs.getString(PREF_FORMAT, null))) }
    var loopOnly by remember { mutableStateOf(loopRange != null) }
    var countIn by remember { mutableStateOf(settings.countIn) }
    var progress by remember { mutableFloatStateOf(-1f) }
    var job by remember { mutableStateOf<Job?>(null) }
    val scope = rememberCoroutineScope()
    val busy = job != null

    fun start() {
        prefs.edit().putString(PREF_FORMAT, format.name).apply()
        val range = if (loopOnly) loopRange else null
        val s = settings.copy(
            countIn = countIn,
            from = range?.start ?: settings.from,
            to = range?.endInclusive ?: settings.to,
        )
        val name = trackFileName(title, mixLabel, loopBars?.takeIf { range != null }?.let { "bars $it" }, format)
        progress = 0f
        job = scope.launch {
            try {
                val file = TrackExporter.export(context, practiceXml, score, s, format, name, title) { progress = it }
                shareTrack(context, file, format)
                onDismiss()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Throwable) {
                Toast.makeText(context, "Couldn't make the track: ${e.message}", Toast.LENGTH_LONG).show()
            } finally {
                job = null
                progress = -1f
            }
        }
    }

    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("Export practice track") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (busy) {
                    Text(if (format.audio) "Making the track…" else "Writing the file…")
                    if (progress > 0f) LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
                    else LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                    return@Column
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (f in ExportFormat.entries) FilterChip(
                        selected = f == format,
                        onClick = { format = f },
                        label = { Text(f.label) },
                    )
                }
                Text(format.note, style = MaterialTheme.typography.bodySmall)
                if (format != ExportFormat.MusicXml) {
                    val what = listOfNotNull(
                        mixLabel,
                        sound.takeIf { format.audio || format == ExportFormat.Midi },
                        "♩ = ${settings.bpm.roundToInt()}",
                    ).joinToString(", ")
                    Text("Uses what the player is set to now: $what.", style = MaterialTheme.typography.bodyMedium)
                }
                if (loopRange != null && format != ExportFormat.MusicXml) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Only the looped bars ($loopBars)", modifier = Modifier.weight(1f))
                        Switch(checked = loopOnly, onCheckedChange = { loopOnly = it })
                    }
                }
                if (format != ExportFormat.MusicXml) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Count in one bar", modifier = Modifier.weight(1f))
                        Switch(checked = countIn, onCheckedChange = { countIn = it })
                    }
                }
            }
        },
        confirmButton = {
            if (!busy) TextButton(onClick = { start() }) { Text("Export") }
        },
        dismissButton = {
            TextButton(onClick = {
                val j = job
                if (j != null) j.cancel() else onDismiss()
            }) { Text("Cancel") }
        },
        modifier = Modifier.padding(8.dp),
    )
}

private fun shareTrack(context: Context, file: File, format: ExportFormat) {
    val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
    val intent = Intent(Intent.ACTION_SEND).apply {
        type = format.mime
        putExtra(Intent.EXTRA_STREAM, uri)
        putExtra(Intent.EXTRA_SUBJECT, file.nameWithoutExtension)
        putExtra(Intent.EXTRA_TITLE, file.name)
        clipData = ClipData.newRawUri(file.name, uri)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    context.startActivity(Intent.createChooser(intent, "Send practice track"))
}
