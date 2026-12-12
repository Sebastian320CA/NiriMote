package dev.nirimote.app

import android.animation.ObjectAnimator
import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.text.InputType
import android.text.SpannableString
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.animation.AccelerateDecelerateInterpolator
import android.view.animation.OvershootInterpolator
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

/** First screen: choose which PC to control. Skipped once a PC is saved. */
class ConnectActivity : Activity() {

    private lateinit var input: EditText
    private lateinit var status: TextView
    private lateinit var connect: Button
    private lateinit var found: LinearLayout
    private lateinit var foundTitle: TextView
    private var discovery: Discovery? = null
    private val seen = HashSet<String>()
    private var checking = false
    private var pulseAnim: ObjectAnimator? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val saved = Prefs.host(this)
        if (saved != null && !intent.getBooleanExtra(EXTRA_CHANGE, false)) {
            startActivity(Intent(this, MainActivity::class.java))
            finish()
            return
        }

        setContentView(buildUi(saved))
        discovery = Discovery(this) { name, hostPort -> addFound(name, hostPort) }
    }

    override fun onStart() {
        super.onStart()
        discovery?.start()
    }

    override fun onStop() {
        discovery?.stop()
        pulseAnim?.cancel()
        super.onStop()
    }

    // --------------------------------------------------------------- UI

    private fun text(content: CharSequence, sizeSp: Float, color: Int, bold: Boolean = false) =
        TextView(this).apply {
            text = content
            setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
            setTextColor(color)
            if (bold) setTypeface(typeface, Typeface.BOLD)
        }

    private fun buildUi(saved: String?): View {
        val muted = getColor(R.color.muted)
        val root = FrameLayout(this).apply {
            background = GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                intArrayOf(Color.parseColor("#0C0E1D"), Color.parseColor("#07080F")),
            )
            applySystemBarPadding()
        }

        // Slowly drifting colour orbs behind the content.
        root.addView(orb(getColor(R.color.accent1), 340, Gravity.TOP or Gravity.START, -120, -100, 22000L, 90f, 70f))
        root.addView(orb(getColor(R.color.accent2), 300, Gravity.CENTER_VERTICAL or Gravity.END, 0, 0, 28000L, -80f, 60f))

        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(22), dp(36), dp(22), dp(28))
        }

        val logo = ImageView(this).apply {
            setImageResource(R.drawable.ic_logo)
            layoutParams = LinearLayout.LayoutParams(dp(96), dp(96))
            alpha = 0f; scaleX = 0.7f; scaleY = 0.7f
            animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(700)
                .setInterpolator(OvershootInterpolator(1.4f)).start()
        }
        column.addView(logo)

        val name = SpannableString("NiriMote").apply {
            setSpan(ForegroundColorSpan(getColor(R.color.accent2)), 4, 8, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            setSpan(StyleSpan(Typeface.BOLD), 4, 8, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        column.addView(text(name, 32f, getColor(R.color.text)).apply {
            gravity = Gravity.CENTER
            setPadding(0, dp(14), 0, dp(4))
        })
        column.addView(text("Your niri desktop, in your pocket.", 15f, muted).apply { gravity = Gravity.CENTER })

        // Card with the address field
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(18), dp(18), dp(18))
            background = roundedRect(getColor(R.color.bg_card), dp(24).toFloat(), Color.parseColor("#26FFFFFF"), dp(1))
        }
        card.addView(text("PC address", 13f, muted, bold = true))

        input = EditText(this).apply {
            hint = "192.168.1.20:8765"
            setHintTextColor(Color.parseColor("#55EEF0FF"))
            setTextColor(getColor(R.color.text))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 17f)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            imeOptions = EditorInfo.IME_ACTION_GO
            setSingleLine()
            setPadding(dp(14), dp(12), dp(14), dp(12))
            background = roundedRect(Color.parseColor("#4D000000"), dp(14).toFloat(), Color.parseColor("#22FFFFFF"), dp(1))
            if (saved != null) setText(saved)
            setOnEditorActionListener { _, actionId, _ ->
                if (actionId == EditorInfo.IME_ACTION_GO) { attemptConnect(); true } else false
            }
        }
        card.addView(input, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            .apply { topMargin = dp(8) })

        status = text("", 13f, Color.parseColor("#FB7185")).apply { setPadding(dp(2), dp(8), 0, 0); minHeight = dp(24) }
        card.addView(status)

        connect = Button(this).apply {
            text = "Connect"
            isAllCaps = false
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
            setTypeface(typeface, Typeface.BOLD)
            stateListAnimator = null
            background = withRipple(gradientRect(dp(16).toFloat(), getColor(R.color.accent1), Color.parseColor("#4A9BF6")))
            setOnClickListener { attemptConnect() }
        }
        card.addView(connect, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52)).apply { topMargin = dp(4) })
        column.addView(card, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            .apply { topMargin = dp(28) })

        // Nearby PCs
        foundTitle = text("Searching your network...", 13f, muted, bold = true).apply {
            setPadding(dp(4), dp(24), 0, dp(8))
            pulse()
        }
        column.addView(foundTitle, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        found = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        column.addView(found, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        column.addView(text("Run  nirimote serve  on your PC. Both devices must be on the same Wi-Fi.", 12.5f, Color.parseColor("#66EEF0FF")).apply {
            gravity = Gravity.CENTER
            setPadding(dp(12), dp(22), dp(12), 0)
        })

        // Staggered entrance
        for (i in 1 until column.childCount) {
            val v = column.getChildAt(i)
            v.alpha = 0f; v.translationY = dp(18).toFloat()
            v.animate().alpha(1f).translationY(0f).setStartDelay(120L + i * 70L).setDuration(500)
                .setInterpolator(AccelerateDecelerateInterpolator()).start()
        }

        val scroll = ScrollView(this).apply {
            isFillViewport = true
            overScrollMode = View.OVER_SCROLL_NEVER
            addView(column, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        }
        // Keep the content a comfortable width on tablets / landscape.
        root.addView(scroll, FrameLayout.LayoutParams(minOf(dp(460), resources.displayMetrics.widthPixels), ViewGroup.LayoutParams.MATCH_PARENT, Gravity.CENTER_HORIZONTAL))
        return root
    }

    private fun orb(color: Int, sizeDp: Int, gravity: Int, mx: Int, my: Int, duration: Long, dx: Float, dy: Float): View {
        val v = View(this)
        v.background = GradientDrawable().apply {
            gradientType = GradientDrawable.RADIAL_GRADIENT
            gradientRadius = dp(sizeDp) / 2f
            colors = intArrayOf((color and 0x00FFFFFF) or 0x66000000, color and 0x00FFFFFF)
            shape = GradientDrawable.OVAL
        }
        v.layoutParams = FrameLayout.LayoutParams(dp(sizeDp), dp(sizeDp), gravity).apply { setMargins(dp(mx), dp(my), 0, 0) }
        ObjectAnimator.ofFloat(v, View.TRANSLATION_X, 0f, dp(dx.toInt()).toFloat()).apply {
            this.duration = duration; repeatCount = ObjectAnimator.INFINITE; repeatMode = ObjectAnimator.REVERSE; start()
        }
        ObjectAnimator.ofFloat(v, View.TRANSLATION_Y, 0f, dp(dy.toInt()).toFloat()).apply {
            this.duration = (duration * 1.3).toLong(); repeatCount = ObjectAnimator.INFINITE; repeatMode = ObjectAnimator.REVERSE; start()
        }
        return v
    }

    private fun View.pulse() {
        pulseAnim = ObjectAnimator.ofFloat(this, View.ALPHA, 1f, 0.45f).apply {
            duration = 900; repeatCount = ObjectAnimator.INFINITE; repeatMode = ObjectAnimator.REVERSE; start()
        }
    }

    // ---------------------------------------------------------- discovery

    private fun addFound(name: String, hostPort: String) {
        if (!seen.add(hostPort)) return
        pulseAnim?.cancel()
        foundTitle.alpha = 1f
        foundTitle.text = "Nearby PCs"

        val row = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(12))
            background = withRipple(roundedRect(Color.parseColor("#1AFFFFFF"), dp(18).toFloat(), Color.parseColor("#22FFFFFF"), dp(1)))
            isClickable = true
            setOnClickListener { input.setText(hostPort); attemptConnect() }
            alpha = 0f
            animate().alpha(1f).setDuration(400).start()
        }
        row.addView(text(name, 16f, getColor(R.color.text), bold = true))
        row.addView(text(hostPort, 13f, getColor(R.color.muted)))
        found.addView(row, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            .apply { bottomMargin = dp(8) })
    }

    // ------------------------------------------------------------ connect

    private fun attemptConnect() {
        if (checking) return
        val hostPort = Prefs.normalize(input.text.toString())
        if (hostPort == null) {
            status.text = "Enter an address like 192.168.1.20:8765"
            return
        }
        checking = true
        status.setTextColor(getColor(R.color.muted))
        status.text = "Contacting $hostPort..."
        connect.isEnabled = false

        thread(name = "nirimote-check") {
            val error = verify(hostPort)
            runOnUiThread {
                checking = false
                connect.isEnabled = true
                if (error == null) {
                    Prefs.setHost(this, hostPort)
                    startActivity(Intent(this, MainActivity::class.java))
                    finish()
                } else {
                    status.setTextColor(Color.parseColor("#FB7185"))
                    status.text = error
                }
            }
        }
    }

    /** Returns null when a NiriMote agent answers at [hostPort], else an error message. */
    private fun verify(hostPort: String): String? {
        var conn: HttpURLConnection? = null
        return try {
            conn = (URL("http://$hostPort/api/info").openConnection() as HttpURLConnection).apply {
                connectTimeout = 3500
                readTimeout = 3500
            }
            if (conn.responseCode != 200) return "That address answered, but it is not a NiriMote agent."
            val body = conn.inputStream.bufferedReader().use { it.readText() }
            if (JSONObject(body).optString("app") == "nirimote") null
            else "That address answered, but it is not a NiriMote agent."
        } catch (e: Exception) {
            "Could not reach $hostPort. Is the agent running and on the same Wi-Fi?"
        } finally {
            conn?.disconnect()
        }
    }

    companion object {
        const val EXTRA_CHANGE = "change_host"
    }
}
