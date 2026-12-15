package com.cryptok.choirscanner.ui

import android.content.SharedPreferences
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONObject

/**
 * How the clean score is drawn (assets/score/layout.js and score.html). Only the drawing changes: the audio
 * always plays the practice file as it is. Saved for all sections, since it is about how you like to read.
 */
data class MusicLayout(
    val staves: Staves = Staves.All,
    val lyrics: Lyrics = Lyrics.All,
    /** 0 = every verse, n = only verse n. */
    val verse: Int = 0,
    val text: TextSize = TextSize.Normal,
    val spacing: Spacing = Spacing.Normal,
    val flow: Flow = Flow.Wrap,
) {
    enum class Staves(val key: String, val label: String) {
        All("all", "Every part"),
        Pairs("pairs", "Two per staff (SA / TB)"),
        BigMine("bigmine", "My part bigger"),
        Mine("mine", "Only my part"),
    }

    enum class Lyrics(val key: String, val label: String) { All("all", "Under every part"), Mine("mine", "Only under my part") }

    enum class TextSize(val factor: Double, val label: String) {
        Small(0.85, "Small"), Normal(1.0, "Normal"), Large(1.25, "Large"), Larger(1.5, "Larger"),
    }

    enum class Spacing(val key: String, val label: String) { Tight("tight", "Tight"), Normal("normal", "Normal"), Roomy("roomy", "Roomy") }

    enum class Flow(val key: String, val label: String) { Wrap("wrap", "Lines down the page"), Line("line", "One long line") }

    fun toJson(): String = JSONObject()
        .put("staves", staves.key)
        .put("lyrics", lyrics.key)
        .put("verse", verse)
        .put("text", text.factor)
        .put("spacing", spacing.key)
        .put("flow", flow.key)
        .toString()

    fun save(prefs: SharedPreferences) = prefs.edit().putString(PREF, toJson()).apply()

    companion object {
        private const val PREF = "score_layout"

        fun load(prefs: SharedPreferences): MusicLayout = runCatching {
            val o = JSONObject(prefs.getString(PREF, null) ?: return MusicLayout())
            MusicLayout(
                staves = Staves.entries.firstOrNull { it.key == o.optString("staves") } ?: Staves.All,
                lyrics = Lyrics.entries.firstOrNull { it.key == o.optString("lyrics") } ?: Lyrics.All,
                verse = o.optInt("verse", 0).coerceAtLeast(0),
                text = TextSize.entries.firstOrNull { it.factor == o.optDouble("text", 1.0) } ?: TextSize.Normal,
                spacing = Spacing.entries.firstOrNull { it.key == o.optString("spacing") } ?: Spacing.Normal,
                flow = Flow.entries.firstOrNull { it.key == o.optString("flow") } ?: Flow.Wrap,
            )
        }.getOrDefault(MusicLayout())
    }
}

/** The "Music layout" panel under the player controls. [verses] is how many lyric verses the music has. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MusicLayoutPanel(layout: MusicLayout, verses: Int, hasMine: Boolean, verseRhythm: Boolean = false, onChange: (MusicLayout) -> Unit) {
    Card(Modifier.fillMaxWidth().padding(8.dp)) {
        Column(
            Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Choice("Staves", MusicLayout.Staves.entries, layout.staves, { it.label },
                enabled = { hasMine || it == MusicLayout.Staves.All || it == MusicLayout.Staves.Pairs }) { onChange(layout.copy(staves = it)) }
            if (!hasMine) Text("Pick your part to use “My part bigger” or “Only my part”.", style = MaterialTheme.typography.bodySmall)
            Choice("Lyrics", MusicLayout.Lyrics.entries, layout.lyrics, { it.label }) { onChange(layout.copy(lyrics = it)) }
            if (verses > 1) {
                Choice("Verse", (0..verses).toList(), layout.verse.coerceAtMost(verses), { if (it == 0) "All" else "$it" }) { onChange(layout.copy(verse = it)) }
                if (verseRhythm) {
                    Text(
                        "Some verses have their own rhythm here (small notes or extra syllables). " +
                            "Pick a verse to hear its rhythm; All plays the normal notes.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
            Choice("Lyric size", MusicLayout.TextSize.entries, layout.text, { it.label }) { onChange(layout.copy(text = it)) }
            Choice("Spacing", MusicLayout.Spacing.entries, layout.spacing, { it.label }) { onChange(layout.copy(spacing = it)) }
            Choice("Show the music as", MusicLayout.Flow.entries, layout.flow, { it.label }) { onChange(layout.copy(flow = it)) }
            if (layout.flow == MusicLayout.Flow.Line) {
                Text("Swipe sideways to scroll. To loop bars, press and hold a bar, then drag.", style = MaterialTheme.typography.bodySmall)
            }
            Text("Pinch the music to make it bigger or smaller.", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 6.dp))
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun <T> Choice(
    title: String,
    options: List<T>,
    selected: T,
    label: (T) -> String,
    enabled: (T) -> Boolean = { true },
    onPick: (T) -> Unit,
) {
    Text(title, style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 6.dp))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        for (o in options) FilterChip(
            selected = o == selected,
            enabled = enabled(o),
            onClick = { onPick(o) },
            label = { Text(label(o)) },
        )
    }
}
