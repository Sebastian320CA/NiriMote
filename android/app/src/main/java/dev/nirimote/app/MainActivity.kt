package dev.nirimote.app

import android.annotation.SuppressLint
import android.app.Activity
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
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView

/**
 * Full-screen host for the panel served by the PC agent.
 * The UI is the agent's web panel, so it updates whenever the agent does.
 */
class MainActivity : Activity() {

    private lateinit var web: WebView
    private lateinit var overlay: LinearLayout
    private lateinit var overlayText: TextView
    private lateinit var origin: String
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
        val host = Prefs.host(this)
        if (host == null) {
            openConnectScreen()
            return
        }
        origin = "http://$host"
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        val root = FrameLayout(this).apply { setBackgroundColor(getColor(R.color.bg)) }

        web = WebView(this).apply {
            setBackgroundColor(getColor(R.color.bg))
            overScrollMode = View.OVER_SCROLL_NEVER
            isVerticalScrollBarEnabled = false
            isHorizontalScrollBarEnabled = false
        }
        configure(web)
        root.addView(web, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        overlay = buildOverlay(host)
        root.addView(overlay, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        overlay.visibility = View.GONE
        setContentView(root)
        applyImeInsets(root)

        if (savedInstanceState != null) web.restoreState(savedInstanceState) else web.loadUrl("$origin/")
    }

    @SuppressLint("SetJavaScriptEnabled", "AddJavascriptInterface")
    private fun configure(view: WebView) {
        val debuggable = applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
        WebView.setWebContentsDebuggingEnabled(debuggable)
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            setSupportMultipleWindows(false)
            mediaPlaybackRequiresUserGesture = true
            cacheMode = WebSettings.LOAD_DEFAULT
            textZoom = 100
        }
        view.addJavascriptInterface(Bridge(), "NiriMoteApp")
        view.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(v: WebView, request: WebResourceRequest): Boolean {
                // Stay on the chosen PC. Links to anything else open in the system browser.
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
                if (request.isForMainFrame) showOffline()
            }

            override fun onRenderProcessGone(v: WebView, detail: RenderProcessGoneDetail): Boolean {
                // Recover from a crashed or killed renderer instead of closing the app.
                recreate()
                return true
            }
        }
    }

    private fun showOffline() {
        failed = true
        overlayText.text = "Can't reach your PC at ${Prefs.host(this)}.\nMake sure the agent is running and you're on the same Wi-Fi."
        overlay.visibility = View.VISIBLE
        handler.removeCallbacks(retry)
        handler.postDelayed(retry, RETRY_MS)
    }

    private fun buildOverlay(host: String): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(getColor(R.color.bg))
            setPadding(dp(28), dp(28), dp(28), dp(28))
            isClickable = true
        }
        box.addView(android.widget.ImageView(this).apply {
            setImageResource(R.drawable.ic_logo)
            alpha = 0.9f
        }, LinearLayout.LayoutParams(dp(84), dp(84)))
        box.addView(TextView(this).apply {
            text = "Waiting for your PC"
            setTextColor(getColor(R.color.text))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 22f)
            setTypeface(typeface, Typeface.BOLD)
            gravity = Gravity.CENTER
            setPadding(0, dp(18), 0, dp(8))
        })
        overlayText = TextView(this).apply {
            text = "Can't reach $host"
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
            setOnClickListener { web.loadUrl("$origin/") }
        }, LinearLayout.LayoutParams(dp(220), dp(50)).apply { topMargin = dp(26) })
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
    }

    // ------------------------------------------------------- lifecycle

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
        // Leave the app instead of walking web history; the panel is a single page.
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

    /** Lift the page above the keyboard while typing in the clipboard box. */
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
    }
}
