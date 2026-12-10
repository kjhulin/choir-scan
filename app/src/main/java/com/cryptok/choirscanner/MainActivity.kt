package com.cryptok.choirscanner

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import com.cryptok.choirscanner.data.Incoming
import com.cryptok.choirscanner.ui.AboutScreen
import com.cryptok.choirscanner.ui.PlayerScreen
import com.cryptok.choirscanner.ui.AppViewModel
import com.cryptok.choirscanner.ui.CropScreen
import com.cryptok.choirscanner.ui.DownloadScreen
import com.cryptok.choirscanner.ui.FailedScreen
import com.cryptok.choirscanner.ui.CheckBarsScreen
import com.cryptok.choirscanner.ui.HomeScreen
import com.cryptok.choirscanner.ui.NextPageScreen
import com.cryptok.choirscanner.ui.StaffMapScreen
import com.cryptok.choirscanner.ui.PdfPagesScreen
import com.cryptok.choirscanner.ui.ProcessingScreen
import com.cryptok.choirscanner.ui.ReviewScreen
import com.cryptok.choirscanner.ui.SavedScreen
import com.cryptok.choirscanner.ui.Screen
import com.cryptok.choirscanner.work.BackgroundWork

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()

    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    /**
     * The first time music is read (Android 13+), asks to show notifications: the progress
     * and "music read" notifications when the app is left while it works. Asked once.
     */
    private fun maybeAskNotifications() {
        if (Build.VERSION.SDK_INT < 33 || BackgroundWork.canNotify(this)) return
        val prefs = getSharedPreferences("choirscan", Context.MODE_PRIVATE)
        if (prefs.getBoolean("askedNotifications", false)) return
        prefs.edit().putBoolean("askedNotifications", true).apply()
        askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    override fun onStart() {
        super.onStart()
        BackgroundWork.appVisible = true
        BackgroundWork.cancelDone(this)
    }

    override fun onStop() {
        BackgroundWork.appVisible = false
        super.onStop()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (savedInstanceState == null) handleIncoming(intent)
        setContent {
            val dark = isSystemInDarkTheme()
            MaterialTheme(colorScheme = if (dark) darkColorScheme() else lightColorScheme()) {
                val screen by vm.screen.collectAsState()
                val reading = screen is Screen.Processing || screen is Screen.Download
                LaunchedEffect(reading) { if (reading) maybeAskNotifications() }
                BackHandler(enabled = screen != Screen.Home) {
                    when (screen) {
                        is Screen.Processing -> Unit // let it finish
                        is Screen.Layout -> vm.backToCrop()
                        is Screen.Crop -> vm.backFromCrop()
                        is Screen.PdfPages -> vm.backFromPdfPages()
                        is Screen.NextPage -> vm.backFromNextPage()
                        is Screen.Player -> vm.go(Screen.Saved((screen as Screen.Player).section))
                        is Screen.CheckBars -> vm.go((screen as Screen.CheckBars).back)
                        is Screen.Saved, is Screen.About -> vm.home()
                        else -> vm.discard()
                    }
                }
                when (val s = screen) {
                    Screen.Home -> HomeScreen(vm)
                    is Screen.PdfPages -> PdfPagesScreen(vm, s)
                    Screen.NextPage -> NextPageScreen(vm)
                    Screen.Crop -> CropScreen(vm)
                    Screen.Layout -> StaffMapScreen(vm)
                    is Screen.Download -> DownloadScreen(vm, s)
                    is Screen.Processing -> ProcessingScreen(vm, s)
                    is Screen.Review -> ReviewScreen(vm, s)
                    is Screen.Saved -> SavedScreen(vm, s.section)
                    is Screen.Player -> PlayerScreen(vm, s.section)
                    is Screen.CheckBars -> CheckBarsScreen(vm, s.section, s.back)
                    is Screen.Failed -> FailedScreen(vm, s)
                    Screen.About -> AboutScreen(vm)
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIncoming(intent)
    }

    /** "Open with" or "Share to" Choir Scan from a PDF or image (Drive, Gmail, Files, another music app...). */
    private fun handleIncoming(intent: Intent?) {
        intent ?: return
        // Reopening from Recents hands back the intent that first started the app; that file was already opened
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        val (uri, type) = Incoming.uriFrom(intent) ?: return
        vm.openShared(uri, type)
    }
}
