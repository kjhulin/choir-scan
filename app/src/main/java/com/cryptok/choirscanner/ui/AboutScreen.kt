package com.cryptok.choirscanner.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.cryptok.choirscanner.BuildConfig

private const val SOURCE_URL = "https://github.com/kjhulin/choir-scan"
private const val PRIVACY_URL = "https://github.com/kjhulin/choir-scan/blob/main/PRIVACY.md"

/** One credited component; [licenseAsset] is a file under assets/licenses/, or null for a link-only notice. */
private data class Credit(
    val name: String,
    val notice: String,
    val license: String,
    val url: String,
    val licenseAsset: String?,
)

private val credits = listOf(
    Credit(
        "Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0",
        "Music recognition. © Christian Liebhardt and contributors. homr main of December 2026, with small " +
            "Choir Scan changes marked \"choirscan:\" in its source; Android adaptations are in this app's own code.",
        "AGPL-3.0", "https://github.com/liebharc/homr", "AGPL-3.0.txt",
    ),
    Credit(
        "homr recognition models (downloaded on first use)",
        "Published unchanged by the homr project under CC BY-SA 4.0. Trained on DeepScoresV2 (CC BY 4.0, Tuggener et al.), " +
            "OpenScore Lieder and String Quartets (CC0), GrandStaff, PDMX (CC BY 4.0) and homr-photo-pages (CC BY-SA 4.0).",
        "CC BY-SA 4.0", "https://github.com/liebharc/homr/blob/main/LICENSE_FAQ.md", null,
    ),
    Credit(
        "Verovio 6.4.1 (draws the clean score)",
        "© RISM Digital Center and contributors. Included unmodified as assets/score/verovio-toolkit-wasm.js; " +
            "you can replace that file with your own build. LGPL-3.0 builds on the GPL-3.0, whose text is also included.",
        "LGPL-3.0", "https://github.com/rism-digital/verovio", "LGPL-3.0.txt",
    ),
    Credit(
        "LAME 3.100 (MP3 export)",
        "© The LAME Project and contributors. The encoder sources are included unmodified and built as their own library " +
            "(libchoirmp3.so), which you can replace with your own build.",
        "LGPL-2.0", "https://lame.sourceforge.io/", "LGPL-2.0.txt",
    ),
    Credit("GNU General Public License v3", "The license the LGPL-3.0 refers to.", "GPL-3.0", "https://www.gnu.org/licenses/gpl-3.0.html", "GPL-3.0.txt"),
    Credit(
        "Leipzig and Bravura music fonts (inside Verovio)",
        "Leipzig © Etienne Darbellay, Jean-François Marti, Laurent Pugin; Bravura © Steinberg Media Technologies GmbH.",
        "OFL-1.1", "https://github.com/rism-digital/leipzig", "OFL-1.1.txt",
    ),
    Credit("ONNX Runtime", "© Microsoft Corporation.", "MIT", "https://github.com/microsoft/onnxruntime", "ONNXRuntime-MIT.txt"),
    Credit("Chaquopy", "© Chaquo Ltd and contributors.", "MIT", "https://chaquo.com/chaquopy/", "Chaquopy-MIT.txt"),
    Credit("Python 3.10", "© Python Software Foundation.", "PSF License", "https://www.python.org/", "Python-PSF.txt"),
    Credit("typing_extensions", "© Python Software Foundation.", "PSF License", "https://github.com/python/typing_extensions", "Python-PSF.txt"),
    Credit("NumPy 1.26", "© NumPy Developers.", "BSD-3-Clause", "https://numpy.org/", "NumPy-BSD-3-Clause.txt"),
    Credit("OpenCV 4.5", "© OpenCV team and contributors.", "Apache-2.0", "https://opencv.org/", "Apache-2.0.txt"),
    Credit("Pillow 11", "© Jeffrey A. Clark and contributors; PIL © Secret Labs AB and Fredrik Lundh.", "HPND", "https://python-pillow.github.io/", "Pillow-HPND.txt"),
    Credit(
        "Android Jetpack (AndroidX, Compose), Kotlin, kotlinx.coroutines",
        "© The Android Open Source Project, © JetBrains s.r.o.",
        "Apache-2.0", "https://developer.android.com/jetpack", "Apache-2.0.txt",
    ),
    Credit(
        "Google ML Kit document scanner and text recognition",
        "© Google LLC. Used under the ML Kit Terms of Service.",
        "ML Kit Terms", "https://developers.google.com/ml-kit/terms", null,
    ),
)

@Composable
fun AboutScreen(vm: AppViewModel) {
    // The license viewer lives inside this screen so About needs no extra navigation state.
    var openLicense by rememberSaveable { mutableStateOf<String?>(null) }
    val asset = openLicense
    if (asset != null) {
        BackHandler { openLicense = null }
        LicenseText(asset, onBack = { openLicense = null })
        return
    }

    val linkColor = MaterialTheme.colorScheme.primary
    Page("About", onBack = vm::home) { mod ->
        Column(
            mod.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("Choir Scan", style = MaterialTheme.typography.titleLarge)
            Text("Version ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})", style = MaterialTheme.typography.bodySmall)

            Text("Privacy", style = MaterialTheme.typography.titleSmall)
            Text("Music is read on this phone. Your photos, PDFs and scores are never uploaded. The only download is the music-reading models, once.")
            Text(link("Privacy policy", PRIVACY_URL, linkColor))

            HorizontalDivider()
            Text("Source code", style = MaterialTheme.typography.titleSmall)
            Text("Choir Scan is free software under the GNU Affero General Public License v3.0, because it includes homr. You can get, change and share its source code:")
            Text(link(SOURCE_URL, SOURCE_URL, linkColor))
            TextButton(onClick = { openLicense = "AGPL-3.0.txt" }) { Text("Read the AGPL-3.0") }

            HorizontalDivider()
            Text("Open-source components", style = MaterialTheme.typography.titleSmall)
            credits.forEach { c ->
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(c.name, style = MaterialTheme.typography.bodyLarge)
                    Text(c.notice, style = MaterialTheme.typography.bodySmall)
                    Text(link(c.url, c.url, linkColor), style = MaterialTheme.typography.bodySmall)
                    if (c.licenseAsset != null) {
                        TextButton(onClick = { openLicense = c.licenseAsset }) { Text("License: ${c.license}") }
                    } else {
                        Text("License: ${c.license}", style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }
    }
}

@Composable
private fun LicenseText(asset: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val text = remember(asset) {
        runCatching { context.assets.open("licenses/$asset").bufferedReader().use { it.readText() } }
            .getOrElse { "License text not found." }
    }
    Page(asset.removeSuffix(".txt"), onBack = onBack) { mod ->
        SelectionContainer(mod.fillMaxSize()) {
            Text(
                text,
                modifier = Modifier.verticalScroll(rememberScrollState()).padding(16.dp),
                fontFamily = FontFamily.Monospace,
                fontSize = 11.sp,
                lineHeight = 14.sp,
            )
        }
    }
}

private fun link(label: String, url: String, color: androidx.compose.ui.graphics.Color): AnnotatedString =
    buildAnnotatedString {
        withLink(LinkAnnotation.Url(url, TextLinkStyles(SpanStyle(color = color, textDecoration = TextDecoration.Underline)))) {
            append(label)
        }
    }
