package dev.nirimote.app

import android.content.Context

/** Stores the address of the PC agent, e.g. `192.168.1.20:8765`. */
object Prefs {
    private const val FILE = "nirimote"
    private const val KEY_HOST = "host"
    const val DEFAULT_PORT = 8765

    fun host(context: Context): String? =
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(KEY_HOST, null)

    fun setHost(context: Context, host: String) {
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putString(KEY_HOST, host).apply()
    }

    /**
     * Normalizes user input to `host:port`. Accepts an optional `http://` prefix and
     * trailing path. Returns null if the result is not a plausible address.
     */
    fun normalize(input: String): String? {
        var text = input.trim().removePrefix("http://").removePrefix("https://")
        text = text.substringBefore('/').trim()
        if (text.isEmpty()) return null
        val host = text.substringBefore(':')
        val port = text.substringAfter(':', "").ifEmpty { DEFAULT_PORT.toString() }
        if (host.isEmpty() || !host.matches(Regex("[A-Za-z0-9.-]+"))) return null
        val portNumber = port.toIntOrNull() ?: return null
        if (portNumber !in 1..65535) return null
        return "$host:$portNumber"
    }
}
