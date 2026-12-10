package com.cryptok.choirscanner.ml

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities

/** What kind of connection the phone has now, for the one-time model download. */
object Network {
    enum class Kind { None, Unmetered, Metered }

    fun kind(context: Context): Kind {
        val cm = context.getSystemService(ConnectivityManager::class.java) ?: return Kind.Unmetered
        val caps = cm.getNetworkCapabilities(cm.activeNetwork ?: return Kind.None) ?: return Kind.None
        if (!caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)) return Kind.None
        // Mobile data, a phone hotspot or a Wi-Fi network marked as metered
        return if (cm.isActiveNetworkMetered) Kind.Metered else Kind.Unmetered
    }
}
