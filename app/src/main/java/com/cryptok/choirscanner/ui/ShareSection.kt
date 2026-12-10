package com.cryptok.choirscanner.ui

import android.content.Context
import android.content.Intent
import android.widget.Toast
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.FileProvider
import com.cryptok.choirscanner.data.Section
import com.cryptok.choirscanner.data.SectionBundle
import kotlinx.coroutines.launch
import java.io.File

/**
 * Shares a saved section as a .choirscan file through the share sheet (WhatsApp, email, Drive...).
 * Each singer who opens it in Choir Scan gets the same practice track and picks their own part.
 */
@Composable
fun rememberShareWithChoir(vm: AppViewModel): (Section) -> Unit {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    return { section ->
        scope.launch {
            val file = runCatching { vm.exportSection(section) }.getOrElse {
                Toast.makeText(context, "Couldn't pack the section: ${it.message}", Toast.LENGTH_LONG).show()
                return@launch
            }
            shareBundle(context, file, section.title)
        }
    }
}

private fun shareBundle(context: Context, file: File, title: String) {
    val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
    val intent = Intent(Intent.ACTION_SEND).apply {
        type = SectionBundle.MIME
        putExtra(Intent.EXTRA_STREAM, uri)
        putExtra(Intent.EXTRA_SUBJECT, "$title (Choir Scan practice track)")
        putExtra(
            Intent.EXTRA_TEXT,
            "Practice track for \"$title\". Open the attached file with the Choir Scan app and pick your part.",
        )
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    context.startActivity(Intent.createChooser(intent, "Share with your choir"))
}

/** Shares the bars a user flagged in Check bars (see [com.cryptok.choirscanner.data.BarFlags]) as a zip. */
@Composable
fun rememberSendBarFlags(vm: AppViewModel): (Section) -> Unit {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    return { section ->
        scope.launch {
            val file = runCatching { vm.exportBarFlags(section) }.getOrElse {
                Toast.makeText(context, "Couldn't pack the bars: ${it.message}", Toast.LENGTH_LONG).show()
                return@launch
            }
            val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = "application/zip"
                putExtra(Intent.EXTRA_STREAM, uri)
                putExtra(Intent.EXTRA_SUBJECT, "Choir Scan bars to fix: ${section.title}")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(Intent.createChooser(intent, "Send bars to fix"))
        }
    }
}

/** Shares a section's staff-label fixes (see [com.cryptok.choirscanner.data.LabelFixes]) as a zip. */
@Composable
fun rememberSendLabelFixes(vm: AppViewModel): (Section) -> Unit {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    return { section ->
        scope.launch {
            val file = runCatching { vm.exportLabelFixes(section) }.getOrElse {
                Toast.makeText(context, "Couldn't pack the fixes: ${it.message}", Toast.LENGTH_LONG).show()
                return@launch
            }
            val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = "application/zip"
                putExtra(Intent.EXTRA_STREAM, uri)
                putExtra(Intent.EXTRA_SUBJECT, "Choir Scan staff fixes: ${section.title}")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(Intent.createChooser(intent, "Send staff fixes"))
        }
    }
}
