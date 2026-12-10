package com.cryptok.choirscanner

import android.app.Application
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.cryptok.choirscanner.ml.Memory
import kotlin.concurrent.thread

class ChoirScanApp : Application() {
    override fun onCreate() {
        super.onCreate()
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(this))
        }
    }

    /** Android is short of memory, or the app went to the background: free the models if idle. */
    @Suppress("DEPRECATION")  // the RUNNING_* levels still arrive before API 34
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level >= TRIM_MEMORY_BACKGROUND || level == TRIM_MEMORY_RUNNING_LOW || level == TRIM_MEMORY_RUNNING_CRITICAL) {
            thread(name = "free-models") { Memory.freeModels() }
        }
    }
}
