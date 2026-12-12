package dev.nirimote.app

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/**
 * Full-screen host for the panel served by the PC agent.
 *
 * The WebView never talks to the network directly. It loads `http://127.0.0.1:<port>`,
 * where a [Relay] forwards everything to the PC over TLS, accepting only the certificate
 * fingerprint that was approved when the PC was added.
 */
class MainActivity : Activity() {

    private lateinit var web: WebView
    private lateinit var overlay: LinearLayout
    private lateinit var overlayTitle: TextView
    private lateinit var overlayText: TextView
    private lateinit var removeButton: Button
    private lateinit var pc: Pc
    private lateinit var origin: String
    private var relay: Relay? = null
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private val handler = Handler(Looper.getMainLooper())
    private var failed = false

    private val retry = object : Runnable {
        override fun run() {
            if (failed) {
                web.loadUrl("$origin/")
                handler.postDelayed(this, RETRY_MS)
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled", "AddJavascriptInterface")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val selected = Prefs.current(this)
        if (selected == null) {
            openConnectScreen()
            return
        }
        pc = selected
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        val relay = Relay(pc.host, pc.port, pc.tls, pc.pin?.let { Tls.fromHex(it) })
        val localPort = relay.start(Prefs.relayPort(this))
        Prefs.setRelayPort(this, localPort)
        this.relay = relay
        origin = "http://127.0.0.1:$localPort"

        val root = FrameLayout(this).apply { setBackgroundColor(getColor(R.color.bg)) }
        web = WebView(this).apply {
            setBackgroundColor(getColor(R.color.bg))
            overScrollMode = View.OVER_SCROLL_NEVER
            isVerticalScrollBarEnabled = false
            isHorizontalScrollBarEnabled = false
        }
        configure(web)
        root.addView(web, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        overlay = buildOverlay()
        root.addView(overlay, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        overlay.visibility = View.GONE
        setContentView(root)
        applyImeInsets(root)

        if (savedInstanceState != null) web.restoreState(savedInstanceState) else web.loadUrl("$origin/")
        if (!pc.tls) checkForUpgrade()
    }

    /** A PC saved as plain HTTP (for example by version 0.1) may now offer TLS. */
    private fun checkForUpgrade() {
        val target = pc
        Thread {
            val probe = Tls.probe(target.host, target.port, 3000)
            if (probe is Tls.Probe.Secure) {
                runOnUiThread {
                    if (isFinishing) return@runOnUiThread
                    startActivity(
                        Intent(this, ConnectActivity::class.java)
                            .putExtra(ConnectActivity.EXTRA_CHANGE, true)
                            .putExtra(ConnectActivity.EXTRA_PREFILL, target.hostPort),
                    )
                    finish()
                }
            }
        }.apply { isDaemon = true }.start()
    }

    @SuppressLint("SetJavaScriptEnabled", "AddJavascriptInterface")
    private fun configure(view: WebView) {
        val debuggable = applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
        WebView.setWebContentsDebuggingEnabled(debuggable)
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = true // needed to read files picked for upload
            setSupportMultipleWindows(false)
            mediaPlaybackRequiresUserGesture = true
            cacheMode = WebSettings.LOAD_DEFAULT
            textZoom = 100
        }
        view.addJavascriptInterface(Bridge(), "NiriMoteApp")

        view.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                v: WebView,
                callback: ValueCallback<Array<Uri>>,
                params: FileChooserParams,
            ): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback
                val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "*/*"
                    putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.mode == FileChooserParams.MODE_OPEN_MULTIPLE)
                }
                return try {
                    startActivityForResult(Intent.createChooser(intent, "Send to PC"), REQUEST_FILE)
                    true
                } catch (_: ActivityNotFoundException) {
                    fileCallback = null
                    callback.onReceiveValue(null)
                    false
                }
            }
        }

        view.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(v: WebView, request: WebResourceRequest): Boolean {
                // Stay on the relay. Links to anything else open in the system browser.
                val url = request.url
                if (url.scheme == "http" && url.authority == origin.removePrefix("http://")) return false
                if (url.scheme == "http" || url.scheme == "https") {
                    try { startActivity(Intent(Intent.ACTION_VIEW, url)) } catch (_: Exception) {}
                }
                return true
            }

            override fun onPageStarted(v: WebView, url: String, favicon: Bitmap?) {
                failed = false
            }

            override fun onPageFinished(v: WebView, url: String) {
                if (!failed) {
                    handler.removeCallbacks(retry)
                    overlay.visibility = View.GONE
                }
            }

            override fun onReceivedError(v: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) showOffline(error.description?.toString().orEmpty())
            }

            override fun onRenderProcessGone(v: WebView, detail: RenderProcessGoneDetail): Boolean {
                // Recover from a crashed or killed renderer instead of closing the app.
                recreate()
                return true
            }
        }
    }

    private fun showOffline(reason: String) {
        failed = true
        val mismatch = relay?.pinMismatch == true
        val cleartextBlocked = reason.contains("CLEARTEXT", ignoreCase = true)
        overlayTitle.text = if (mismatch) "This PC's identity changed" else "Waiting for your PC"
        overlayText.text = when {
            mismatch -> "The certificate of ${pc.name} is not the one you approved. If you reinstalled the agent, remove this PC and add it again. Otherwise someone may be intercepting your connection."
            cleartextBlocked -> "Android blocked the local connection used by the app ($reason). Please report this."
            else -> "Can't reach ${pc.name} at ${pc.hostPort}.\nMake sure the agent is running and you're on the same Wi-Fi."
        }
        removeButton.visibility = if (mismatch) View.VISIBLE else View.GONE
        overlay.visibility = View.VISIBLE
        handler.removeCallbacks(retry)
        if (!mismatch) handler.postDelayed(retry, RETRY_MS)
    }

    private fun buildOverlay(): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(getColor(R.color.bg))
            setPadding(dp(28), dp(28), dp(28), dp(28))
            isClickable = true
        }
        box.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_logo)
            alpha = 0.9f
        }, LinearLayout.LayoutParams(dp(84), dp(84)))
        overlayTitle = TextView(this).apply {
            text = "Waiting for your PC"
            setTextColor(getColor(R.color.text))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 22f)
            setTypeface(typeface, Typeface.BOLD)
            gravity = Gravity.CENTER
            setPadding(0, dp(18), 0, dp(8))
        }
        box.addView(overlayTitle)
        overlayText = TextView(this).apply {
            setTextColor(getColor(R.color.muted))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
            gravity = Gravity.CENTER
        }
        box.addView(overlayText)
        box.addView(Button(this).apply {
            text = "Try again now"
            isAllCaps = false
            setTextColor(Color.WHITE)
            stateListAnimator = null
            background = withRipple(gradientRect(dp(16).toFloat(), getColor(R.color.accent1), Color.parseColor("#4A9BF6")))
            setOnClickListener { relay?.let { web.loadUrl("$origin/") } }
        }, LinearLayout.LayoutParams(dp(220), dp(50)).apply { topMargin = dp(26) })
        removeButton = Button(this).apply {
            text = "Remove this PC"
            isAllCaps = false
            setTextColor(Color.parseColor("#FB7185"))
            stateListAnimator = null
            background = withRipple(roundedRect(Color.parseColor("#1AFB7185"), dp(16).toFloat(), Color.parseColor("#55FB7185"), dp(1)))
            setOnClickListener { Prefs.remove(this@MainActivity, pc); openConnectScreen() }
            visibility = View.GONE
        }
        box.addView(removeButton, LinearLayout.LayoutParams(dp(220), dp(50)).apply { topMargin = dp(10) })
        box.addView(Button(this).apply {
            text = "Change PC"
            isAllCaps = false
            setTextColor(getColor(R.color.text))
            stateListAnimator = null
            background = withRipple(roundedRect(Color.parseColor("#1AFFFFFF"), dp(16).toFloat(), Color.parseColor("#26FFFFFF"), dp(1)))
            setOnClickListener { openConnectScreen() }
        }, LinearLayout.LayoutParams(dp(220), dp(50)).apply { topMargin = dp(10) })
        return box
    }

    private fun openConnectScreen() {
        startActivity(Intent(this, ConnectActivity::class.java).putExtra(ConnectActivity.EXTRA_CHANGE, true))
        finish()
    }

    /** Called from the web panel through `window.NiriMoteApp`. */
    private inner class Bridge {
        @JavascriptInterface
        fun setKeepScreenOn(on: Boolean) {
            runOnUiThread {
                if (on) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            }
        }

        @JavascriptInterface
        fun changeHost() {
            runOnUiThread { openConnectScreen() }
        }

        // The access token lives in the app's private storage, keyed by PC.
        @JavascriptInterface
        fun getToken(): String = Prefs.token(this@MainActivity, pc)

        @JavascriptInterface
        fun setToken(token: String) = Prefs.setToken(this@MainActivity, pc, token)

        @JavascriptInterface
        fun clearToken() = Prefs.setToken(this@MainActivity, pc, "")
    }

    // ------------------------------------------------------- lifecycle

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == REQUEST_FILE) {
            val callback = fileCallback
            fileCallback = null
            val uris: Array<Uri>? = if (resultCode == RESULT_OK && data != null) {
                val clip = data.clipData
                when {
                    clip != null -> Array(clip.itemCount) { clip.getItemAt(it).uri }
                    data.data != null -> arrayOf(data.data!!)
                    else -> null
                }
            } else null
            callback?.onReceiveValue(uris)
            return
        }
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
    }

    override fun onResume() {
        super.onResume()
        if (::web.isInitialized) web.onResume()
        hideSystemUi()
    }

    override fun onPause() {
        if (::web.isInitialized) web.onPause()
        super.onPause()
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        relay?.stop()
        if (::web.isInitialized) {
            (web.parent as? ViewGroup)?.removeView(web)
            web.destroy()
        }
        super.onDestroy()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::web.isInitialized) web.saveState(outState)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemUi()
    }

    @Deprecated("Uses the legacy back handling on purpose; the panel has no history.")
    override fun onBackPressed() {
        finish()
    }

    @Suppress("DEPRECATION")
    private fun hideSystemUi() {
        if (Build.VERSION.SDK_INT >= 30) {
            window.setDecorFitsSystemWindows(false)
            window.insetsController?.let {
                it.hide(WindowInsets.Type.systemBars())
                it.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } else {
            window.decorView.systemUiVisibility = (
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or
                    View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or
                    View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                )
        }
    }

    /** Lift the page above the keyboard while typing. */
    @Suppress("DEPRECATION")
    private fun applyImeInsets(root: View) {
        root.setOnApplyWindowInsetsListener { view, insets ->
            val bottom = if (Build.VERSION.SDK_INT >= 30) insets.getInsets(WindowInsets.Type.ime()).bottom else 0
            view.setPadding(0, 0, 0, bottom)
            insets
        }
    }

    companion object {
        private const val RETRY_MS = 4000L
        private const val REQUEST_FILE = 4711
    }
}
