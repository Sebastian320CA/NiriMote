package dev.nirimote.app

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Handler
import android.os.Looper
import java.util.ArrayDeque

/**
 * Finds NiriMote agents on the local network through mDNS (`_nirimote._tcp`).
 * Results are delivered on the main thread.
 */
class Discovery(
    context: Context,
    private val onFound: (name: String, hostPort: String) -> Unit,
) {
    private val nsd = context.getSystemService(Context.NSD_SERVICE) as NsdManager
    private val main = Handler(Looper.getMainLooper())
    private val queue = ArrayDeque<NsdServiceInfo>()
    private var resolving = false
    private var running = false

    private val listener = object : NsdManager.DiscoveryListener {
        override fun onDiscoveryStarted(serviceType: String) {}
        override fun onDiscoveryStopped(serviceType: String) {}
        override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) { running = false }
        override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {}
        override fun onServiceLost(service: NsdServiceInfo) {}
        override fun onServiceFound(service: NsdServiceInfo) {
            main.post { queue.add(service); resolveNext() }
        }
    }

    fun start() {
        if (running) return
        running = true
        try {
            nsd.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, listener)
        } catch (_: Exception) {
            running = false
        }
    }

    fun stop() {
        if (!running) return
        running = false
        try { nsd.stopServiceDiscovery(listener) } catch (_: Exception) {}
        queue.clear()
    }

    @Suppress("DEPRECATION")
    private fun resolveNext() {
        if (resolving) return
        val next = queue.poll() ?: return
        resolving = true
        try {
            nsd.resolveService(next, object : NsdManager.ResolveListener {
                override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
                    main.post { resolving = false; resolveNext() }
                }

                override fun onServiceResolved(info: NsdServiceInfo) {
                    val address = info.host?.hostAddress
                    main.post {
                        if (address != null && !address.contains(':')) {
                            onFound(info.serviceName, "$address:${info.port}")
                        }
                        resolving = false
                        resolveNext()
                    }
                }
            })
        } catch (_: Exception) {
            resolving = false
        }
    }

    companion object {
        const val SERVICE_TYPE = "_nirimote._tcp."
    }
}
