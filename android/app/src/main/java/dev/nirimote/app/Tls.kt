package dev.nirimote.app

import java.io.ByteArrayOutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLException
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager

/**
 * Certificate pinning helpers. The agent uses a self-signed certificate, so the app does
 * not rely on certificate authorities. It records the SHA-256 fingerprint of the agent's
 * certificate once (after you compare it with the PC's screen) and refuses any other.
 *
 * This file has no Android imports on purpose, so it can be tested on a plain JVM.
 */
object Tls {

    fun sha256(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

    fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }

    fun fromHex(text: String): ByteArray? {
        if (text.length % 2 != 0 || !text.matches(Regex("[0-9a-fA-F]+"))) return null
        return ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    }

    /** First 8 bytes in four groups, e.g. `A1B2 C3D4 E5F6 0718`. Matches the agent's output. */
    fun short(fingerprintHex: String): String =
        fingerprintHex.take(16).uppercase().chunked(4).joinToString(" ")

    /**
     * Accepts only a server whose leaf certificate matches [pin]. With a null pin it accepts
     * any certificate but reports its fingerprint through [onCert] (used once, to show it to
     * the user for approval).
     */
    class PinTrustManager(
        private val pin: ByteArray?,
        private val onCert: (ByteArray) -> Unit = {},
    ) : X509TrustManager {
        @Volatile var mismatch = false

        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
            val leaf = chain?.firstOrNull() ?: throw CertificateException("empty certificate chain")
            val fp = sha256(leaf.encoded)
            onCert(fp)
            if (pin != null && !MessageDigest.isEqual(fp, pin)) {
                mismatch = true
                throw CertificateException("certificate does not match the pinned fingerprint")
            }
        }

        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
            throw CertificateException("client certificates are not used")
        }

        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    fun connectTls(host: String, port: Int, trust: X509TrustManager, timeoutMs: Int): SSLSocket {
        val plain = Socket()
        try {
            plain.connect(InetSocketAddress(host, port), timeoutMs)
            plain.soTimeout = timeoutMs
            val context = SSLContext.getInstance("TLS")
            context.init(null, arrayOf(trust), null)
            val socket = context.socketFactory.createSocket(plain, host, port, true) as SSLSocket
            socket.startHandshake()
            socket.soTimeout = 0
            return socket
        } catch (e: Exception) {
            try { plain.close() } catch (_: Exception) {}
            throw e
        }
    }

    sealed class Probe {
        /** The PC speaks TLS; [fingerprintHex] is the SHA-256 of its certificate. */
        data class Secure(val fingerprintHex: String) : Probe()
        /** The PC answers, but without TLS. */
        object Plain : Probe()
        data class Failed(val reason: String) : Probe()
    }

    /** Find out how the agent at [host]:[port] talks, without trusting it yet. */
    fun probe(host: String, port: Int, timeoutMs: Int = 4000): Probe {
        var captured: ByteArray? = null
        try {
            connectTls(host, port, PinTrustManager(null) { captured = it }, timeoutMs).close()
            return Probe.Secure(hex(captured ?: return Probe.Failed("no certificate")))
        } catch (e: SSLException) {
            // Not a TLS server: check whether plain HTTP answers instead.
            return try {
                Socket().use { it.connect(InetSocketAddress(host, port), timeoutMs) }
                Probe.Plain
            } catch (inner: Exception) {
                Probe.Failed(inner.message ?: "connection failed")
            }
        } catch (e: Exception) {
            return Probe.Failed(e.message ?: "connection failed")
        }
    }

    /** Minimal HTTP GET (no redirects, `Connection: close`). Returns the body of a 200 response. */
    fun httpGet(host: String, port: Int, path: String, tls: Boolean, pin: ByteArray?, timeoutMs: Int = 4000): String? {
        val socket: Socket = if (tls) connectTls(host, port, PinTrustManager(pin), timeoutMs)
        else Socket().also { it.connect(InetSocketAddress(host, port), timeoutMs); it.soTimeout = timeoutMs }
        socket.use { s ->
            s.soTimeout = timeoutMs
            s.getOutputStream().apply {
                write("GET $path HTTP/1.1\r\nHost: $host:$port\r\nConnection: close\r\nAccept: application/json\r\n\r\n".toByteArray())
                flush()
            }
            val buffer = ByteArrayOutputStream()
            val chunk = ByteArray(4096)
            while (true) {
                val n = s.getInputStream().read(chunk)
                if (n < 0) break
                buffer.write(chunk, 0, n)
                if (buffer.size() > 64 * 1024) break
            }
            val text = buffer.toString("UTF-8")
            val split = text.indexOf("\r\n\r\n")
            if (split < 0 || !text.startsWith("HTTP/1.1 200") && !text.startsWith("HTTP/1.0 200")) return null
            return text.substring(split + 4)
        }
    }
}
