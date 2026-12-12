package dev.nirimote.app

import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import kotlin.concurrent.thread

/**
 * A tiny TCP relay on the phone's loopback interface.
 *
 * The WebView talks plain HTTP/WebSocket to `127.0.0.1:<port>`; this relay forwards the
 * bytes to the PC over TLS and only accepts the certificate you pinned. That keeps the
 * certificate check in code we control, instead of depending on how each WebView version
 * treats self-signed certificates (WebSockets in particular).
 *
 * No Android imports: testable on a plain JVM.
 */
class Relay(
    private val host: String,
    private val port: Int,
    private val tls: Boolean,
    private val pin: ByteArray?,
) {
    private var server: ServerSocket? = null
    private val open = java.util.Collections.synchronizedSet(HashSet<Socket>())

    /** True once the PC presented a certificate that is not the pinned one. */
    @Volatile var pinMismatch = false
        private set

    /** Starts listening. Tries [preferredPort] first so the page origin stays stable. */
    fun start(preferredPort: Int): Int {
        val loopback = InetAddress.getByAddress(byteArrayOf(127, 0, 0, 1))
        val socket = try {
            ServerSocket().apply { reuseAddress = true; bind(InetSocketAddress(loopback, preferredPort), 64) }
        } catch (_: IOException) {
            ServerSocket().apply { reuseAddress = true; bind(InetSocketAddress(loopback, 0), 64) }
        }
        server = socket
        thread(name = "nirimote-relay", isDaemon = true) {
            while (!socket.isClosed) {
                val client = try { socket.accept() } catch (_: IOException) { break }
                thread(name = "nirimote-relay-conn", isDaemon = true) { serve(client) }
            }
        }
        return socket.localPort
    }

    fun stop() {
        try { server?.close() } catch (_: IOException) {}
        synchronized(open) { open.toList() }.forEach { closeQuietly(it) }
    }

    private fun serve(client: Socket) {
        var upstream: Socket? = null
        try {
            client.tcpNoDelay = true
            open.add(client)
            upstream = connectUpstream()
            open.add(upstream)
            val up = upstream
            val forward = thread(name = "nirimote-relay-up", isDaemon = true) {
                pipe(client.getInputStream(), up.getOutputStream())
                closeQuietly(up); closeQuietly(client)
            }
            pipe(up.getInputStream(), client.getOutputStream())
            closeQuietly(up); closeQuietly(client)
            forward.join(500)
        } catch (_: Exception) {
            // Connection failed or the certificate did not match: drop the client.
        } finally {
            closeQuietly(client)
            upstream?.let { closeQuietly(it) }
            open.remove(client)
            upstream?.let { open.remove(it) }
        }
    }

    private fun connectUpstream(): Socket {
        if (!tls) {
            // Not `Socket().apply { ... }`: inside apply, `port` would mean Socket.getPort().
            val plain = Socket()
            plain.connect(InetSocketAddress(host, port), CONNECT_TIMEOUT_MS)
            plain.tcpNoDelay = true
            return plain
        }
        val trust = Tls.PinTrustManager(pin)
        try {
            return Tls.connectTls(host, port, trust, CONNECT_TIMEOUT_MS).apply { tcpNoDelay = true; pinMismatch = false }
        } catch (e: Exception) {
            if (trust.mismatch) pinMismatch = true
            throw e
        }
    }

    private fun pipe(input: InputStream, output: OutputStream) {
        val buffer = ByteArray(16 * 1024)
        try {
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                output.write(buffer, 0, n)
                output.flush()
            }
        } catch (_: IOException) {
            // The other side went away.
        }
    }

    private fun closeQuietly(socket: Socket) {
        try { socket.close() } catch (_: IOException) {}
    }

    companion object {
        private const val CONNECT_TIMEOUT_MS = 4000
    }
}
