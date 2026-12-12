package dev.nirimote.app

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import kotlin.random.Random

/** A PC the phone knows about. [pin] is the SHA-256 of its certificate (hex) when [tls] is true. */
data class Pc(val name: String, val hostPort: String, val tls: Boolean, val pin: String?) {
    val host: String get() = hostPort.substringBeforeLast(':')
    val port: Int get() = hostPort.substringAfterLast(':').toInt()
}

/** Saved PCs, the selected PC, per-PC access tokens and the relay port. */
object Prefs {
    private const val FILE = "nirimote"
    private const val KEY_PCS = "pcs"
    private const val KEY_CURRENT = "current"
    private const val KEY_RELAY_PORT = "relay_port"
    private const val KEY_LEGACY_HOST = "host"
    const val DEFAULT_PORT = 8765

    private fun sp(context: Context) = context.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    // ---- PCs ----------------------------------------------------------

    fun pcs(context: Context): List<Pc> {
        val prefs = sp(context)
        val list = mutableListOf<Pc>()
        try {
            val array = JSONArray(prefs.getString(KEY_PCS, "[]"))
            for (i in 0 until array.length()) {
                val o = array.getJSONObject(i)
                list += Pc(o.getString("name"), o.getString("host"), o.getBoolean("tls"), o.optString("pin").ifEmpty { null })
            }
        } catch (_: Exception) {
            return emptyList()
        }
        // Migrate the single plain-HTTP PC saved by version 0.1.
        val legacy = prefs.getString(KEY_LEGACY_HOST, null)
        if (list.isEmpty() && legacy != null) {
            val pc = Pc(legacy, legacy, false, null)
            save(context, listOf(pc))
            prefs.edit().remove(KEY_LEGACY_HOST).putString(KEY_CURRENT, legacy).apply()
            return listOf(pc)
        }
        return list
    }

    private fun save(context: Context, list: List<Pc>) {
        val array = JSONArray()
        list.forEach {
            array.put(JSONObject().put("name", it.name).put("host", it.hostPort).put("tls", it.tls).put("pin", it.pin ?: ""))
        }
        sp(context).edit().putString(KEY_PCS, array.toString()).apply()
    }

    fun current(context: Context): Pc? {
        val all = pcs(context)
        val key = sp(context).getString(KEY_CURRENT, null)
        return all.firstOrNull { it.hostPort == key } ?: all.firstOrNull()
    }

    fun select(context: Context, pc: Pc) {
        sp(context).edit().putString(KEY_CURRENT, pc.hostPort).apply()
    }

    /** Adds or replaces the PC with the same address and makes it the selected one. */
    fun upsert(context: Context, pc: Pc) {
        val rest = pcs(context).filter { it.hostPort != pc.hostPort }
        save(context, rest + pc)
        select(context, pc)
    }

    fun remove(context: Context, pc: Pc) {
        save(context, pcs(context).filter { it.hostPort != pc.hostPort })
        sp(context).edit().remove("token:${pc.hostPort}").apply()
        if (sp(context).getString(KEY_CURRENT, null) == pc.hostPort) sp(context).edit().remove(KEY_CURRENT).apply()
    }

    // ---- tokens (kept natively so they survive relay port changes) ------

    fun token(context: Context, pc: Pc): String = sp(context).getString("token:${pc.hostPort}", "") ?: ""

    fun setToken(context: Context, pc: Pc, token: String) {
        sp(context).edit().putString("token:${pc.hostPort}", token).apply()
    }

    // ---- relay --------------------------------------------------------

    /** A stable local port, so the page origin (and its localStorage) stays the same between launches. */
    fun relayPort(context: Context): Int {
        val prefs = sp(context)
        var port = prefs.getInt(KEY_RELAY_PORT, 0)
        if (port == 0) {
            port = Random.nextInt(40000, 60000)
            prefs.edit().putInt(KEY_RELAY_PORT, port).apply()
        }
        return port
    }

    fun setRelayPort(context: Context, port: Int) {
        sp(context).edit().putInt(KEY_RELAY_PORT, port).apply()
    }

    // ---- input --------------------------------------------------------

    /**
     * Normalizes user input to `host:port`. Accepts an optional scheme and trailing path.
     * Returns null if the result is not a plausible address.
     */
    fun normalize(input: String): String? {
        var text = input.trim().removePrefix("https://").removePrefix("http://")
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
