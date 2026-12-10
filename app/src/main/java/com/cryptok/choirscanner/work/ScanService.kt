package com.cryptok.choirscanner.work

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.cryptok.choirscanner.MainActivity
import com.cryptok.choirscanner.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

/**
 * Keeps reading the music when Choir Scan is left or the screen turns off.
 *
 * The work itself stays in AppViewModel (so the in-app progress screen is unchanged). While
 * it runs, [ScanService] is a foreground service: Android keeps the app's process alive, a
 * partial wake lock keeps the CPU going with the screen off, and a notification shows the
 * same progress as the app. When the work ends with the app out of sight, a notification
 * says what's next (check the staves, choose the bars) and opens the app there.
 */
object BackgroundWork {
    /** What the app is doing, for the notification; null when nothing runs. */
    data class Progress(val text: String, val fraction: Float, val title: String = "Reading the music")

    private val _progress = MutableStateFlow<Progress?>(null)
    val progress: StateFlow<Progress?> = _progress

    /** Choir Scan is on screen (set by MainActivity); then no "done" notification is needed. */
    @Volatile
    var appVisible = false

    /**
     * Android refused the foreground service for the current reading, so it only keeps going while
     * Choir Scan stays open; the progress screen says so. Null while it's allowed (or nothing runs).
     */
    private val _refused = MutableStateFlow<String?>(null)
    val refused: StateFlow<String?> = _refused

    internal fun refuse(why: String) {
        if (_progress.value != null) _refused.value = why
    }

    /** Starts the foreground service. Call while the app is on screen (Android refuses it from the background). */
    fun start(ctx: Context, first: Progress) {
        _progress.value = first
        _refused.value = null
        cancelDone(ctx)
        runCatching {
            ContextCompat.startForegroundService(ctx, Intent(ctx, ScanService::class.java))
        }.onFailure { e ->
            Log.w(TAG, "Couldn't start the reading service", e)
            refuse("${e.javaClass.simpleName}: ${e.message}")
        }
    }

    fun update(p: Progress) {
        if (_progress.value != null) _progress.value = p
    }

    /**
     * The work ended. [title]/[text] say what's next; they're posted as a notification only
     * when the app isn't on screen.
     */
    fun finish(ctx: Context, title: String?, text: String?) {
        if (_progress.value == null) return
        // The service sees this and stops itself; stopping it from here could land before its
        // startForeground, which Android punishes with a crash
        _progress.value = null
        _refused.value = null
        if (title != null && !appVisible) postDone(ctx, title, text)
    }

    fun cancelDone(ctx: Context) {
        NotificationManagerCompat.from(ctx).cancel(DONE_ID)
    }

    internal const val TAG = "ChoirScan"
    internal const val PROGRESS_ID = 41
    private const val DONE_ID = 42
    internal const val CHANNEL_PROGRESS = "reading"
    private const val CHANNEL_DONE = "read_done"

    internal fun channels(ctx: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_PROGRESS, "Reading music", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Progress while a score is read"
                setShowBadge(false)
            },
        )
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_DONE, "Music ready", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "When a score has been read and needs you"
            },
        )
    }

    /** Brings Choir Scan back where it was (MainActivity is singleTask; the screen is in the view model). */
    internal fun openApp(ctx: Context): PendingIntent {
        val intent = Intent(ctx, MainActivity::class.java)
            .setAction(Intent.ACTION_MAIN)
            .addCategory(Intent.CATEGORY_LAUNCHER)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        return PendingIntent.getActivity(
            ctx, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    private fun postDone(ctx: Context, title: String, text: String?) {
        if (!canNotify(ctx)) return
        channels(ctx)
        val n = NotificationCompat.Builder(ctx, CHANNEL_DONE)
            .setSmallIcon(R.drawable.ic_notify)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setContentIntent(openApp(ctx))
            .setAutoCancel(true)
            .setCategory(NotificationCompat.CATEGORY_STATUS)
            .build()
        runCatching { NotificationManagerCompat.from(ctx).notify(DONE_ID, n) }
    }

    fun canNotify(ctx: Context): Boolean =
        Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
}

class ScanService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var wakeLock: PowerManager.WakeLock? = null
    private var started = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        BackgroundWork.channels(this)
        val now = BackgroundWork.progress.value
        // startForeground must be called after startForegroundService, even if the work already ended.
        // Android 15+ prefers mediaProcessing (reading a score is processing media), but each type has its
        // own daily time budget and rules: if Android refuses it, try dataSync.
        val types = when {
            Build.VERSION.SDK_INT >= 35 -> listOf(ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROCESSING, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
            Build.VERSION.SDK_INT >= 29 -> listOf(ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
            else -> listOf(0)
        }
        val notification = build(now ?: BackgroundWork.Progress("Reading the music", 0f))
        val refusals = mutableListOf<String>()
        val ok = types.any { type ->
            try {
                // Not ServiceCompat.startForeground: on Android 14+ it masks the type with the types Android 14
                // knew, which turns mediaProcessing (added in 15) into "none", refused for apps targeting 14+
                if (Build.VERSION.SDK_INT >= 29) startForeground(BackgroundWork.PROGRESS_ID, notification, type)
                else startForeground(BackgroundWork.PROGRESS_ID, notification)
                if (refusals.isNotEmpty()) Log.i(BackgroundWork.TAG, "Reading service started as type $type after: $refusals")
                true
            } catch (e: Exception) {
                Log.w(BackgroundWork.TAG, "Reading service refused as type $type", e)
                refusals += "type $type: ${e.javaClass.simpleName}: ${e.message}"
                false
            }
        }
        if (!ok) {
            // The work still runs while the app lives; the progress screen asks to keep it open
            BackgroundWork.refuse(refusals.joinToString("; "))
            stopSelf()
            return START_NOT_STICKY
        }
        if (now == null) {
            stop()
            return START_NOT_STICKY
        }
        if (!started) {
            started = true
            acquireWakeLock()
            scope.launch {
                var lastText: String? = null
                var lastPercent = -1
                BackgroundWork.progress.collect { p ->
                    if (p == null) {
                        stop()
                        return@collect
                    }
                    val percent = (p.fraction * 100).roundToInt()
                    if (p.text != lastText || percent != lastPercent) {
                        lastText = p.text
                        lastPercent = percent
                        if (BackgroundWork.canNotify(this@ScanService)) {
                            runCatching { NotificationManagerCompat.from(this@ScanService).notify(BackgroundWork.PROGRESS_ID, build(p)) }
                        }
                        // Android drops notification updates sent faster than a few a second
                        delay(UPDATE_MS)
                    }
                }
            }
        }
        return START_NOT_STICKY
    }

    private fun build(p: BackgroundWork.Progress): Notification =
        NotificationCompat.Builder(this, BackgroundWork.CHANNEL_PROGRESS)
            .setSmallIcon(R.drawable.ic_notify)
            .setContentTitle(p.title)
            .setContentText(p.text)
            .setProgress(100, (p.fraction * 100).roundToInt().coerceIn(0, 100), p.fraction <= 0f)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setContentIntent(BackgroundWork.openApp(this))
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .build()

    private fun acquireWakeLock() {
        val pm = getSystemService(POWER_SERVICE) as PowerManager
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ChoirScan:reading").apply {
            setReferenceCounted(false)
            // A safety net: a whole score takes minutes, never this long
            acquire(WAKE_LOCK_MS)
        }
    }

    private fun stop() {
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onTimeout(startId: Int, fgsType: Int) {
        // Android 15+ time limit for this kind of service (hours; reading takes minutes)
        stop()
    }

    override fun onDestroy() {
        wakeLock?.takeIf { it.isHeld }?.release()
        wakeLock = null
        scope.cancel()
        super.onDestroy()
    }

    private companion object {
        const val UPDATE_MS = 500L
        const val WAKE_LOCK_MS = 30 * 60 * 1000L
    }
}
