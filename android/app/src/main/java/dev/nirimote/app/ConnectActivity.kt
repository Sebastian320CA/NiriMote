package dev.nirimote.app

import android.animation.ObjectAnimator
import android.app.Activity
import android.app.AlertDialog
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
import kotlin.concurrent.thread

/** First screen: choose which PC to control, and approve its certificate the first time. */
class ConnectActivity : Activity() {

    private lateinit var input: EditText
    private lateinit var status: TextView
    private lateinit var connect: Button
    private lateinit var found: LinearLayout
    private lateinit var foundTitle: TextView
    private lateinit var saved: LinearLayout
    private lateinit var savedTitle: TextView
    private var discovery: Discovery? = null
    private val seen = HashSet<String>()
    private var checking = false
    private var pulseAnim: ObjectAnimator? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (Prefs.current(this) != null && !intent.getBooleanExtra(EXTRA_CHANGE, false)) {
            startActivity(Intent(this, MainActivity::class.java))
            finish()
            return
        }

        setContentView(buildUi())
        refreshSaved()
        intent.getStringExtra(EXTRA_PREFILL)?.let {
            input.setText(it)
            status.setTextColor(getColor(R.color.muted))
            status.text = "This PC now uses encryption. Tap Connect to verify its certificate."
        }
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

    private fun matchWrap() = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)

    private fun buildUi(): View {
        val muted = getColor(R.color.muted)
        val root = FrameLayout(this).apply {
            background = GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                intArrayOf(Color.parseColor("#0C0E1D"), Color.parseColor("#07080F")),
            )
            applySystemBarPadding()
        }

        root.addView(orb(getColor(R.color.accent1), 340, Gravity.TOP or Gravity.START, -120, -100, 22000L, 90f, 70f))
        root.addView(orb(getColor(R.color.accent2), 300, Gravity.CENTER_VERTICAL or Gravity.END, 0, 0, 28000L, -80f, 60f))

        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(22), dp(36), dp(22), dp(28))
        }

        column.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_logo)
            layoutParams = LinearLayout.LayoutParams(dp(96), dp(96))
            alpha = 0f; scaleX = 0.7f; scaleY = 0.7f
            animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(700)
                .setInterpolator(OvershootInterpolator(1.4f)).start()
        })

        val name = SpannableString("NiriMote").apply {
            setSpan(ForegroundColorSpan(getColor(R.color.accent2)), 4, 8, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            setSpan(StyleSpan(Typeface.BOLD), 4, 8, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        column.addView(text(name, 32f, getColor(R.color.text)).apply {
            gravity = Gravity.CENTER
            setPadding(0, dp(14), 0, dp(4))
        })
        column.addView(text("Your niri desktop, in your pocket.", 15f, muted).apply { gravity = Gravity.CENTER })

        // Saved PCs
        savedTitle = text("Your PCs", 13f, muted, bold = true).apply { setPadding(dp(4), dp(26), 0, dp(8)) }
        column.addView(savedTitle, matchWrap())
        saved = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        column.addView(saved, matchWrap())

        // Address card
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(18), dp(18), dp(18))
            background = roundedRect(getColor(R.color.bg_card), dp(24).toFloat(), Color.parseColor("#26FFFFFF"), dp(1))
        }
        card.addView(text("Add a PC", 13f, muted, bold = true))

        input = EditText(this).apply {
            hint = "192.168.0.26:8765"
            setHintTextColor(Color.parseColor("#55EEF0FF"))
            setTextColor(getColor(R.color.text))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 17f)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            imeOptions = EditorInfo.IME_ACTION_GO
            setSingleLine()
            setPadding(dp(14), dp(12), dp(14), dp(12))
            background = roundedRect(Color.parseColor("#4D000000"), dp(14).toFloat(), Color.parseColor("#22FFFFFF"), dp(1))
            setOnEditorActionListener { _, actionId, _ ->
                if (actionId == EditorInfo.IME_ACTION_GO) { attemptConnect(); true } else false
            }
        }
        card.addView(input, matchWrap().apply { topMargin = dp(8) })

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
        column.addView(card, matchWrap().apply { topMargin = dp(22) })

        // Nearby PCs
        foundTitle = text("Searching your network...", 13f, muted, bold = true).apply {
            setPadding(dp(4), dp(24), 0, dp(8))
            pulseAnim = ObjectAnimator.ofFloat(this, View.ALPHA, 1f, 0.45f).apply {
                duration = 900; repeatCount = ObjectAnimator.INFINITE; repeatMode = ObjectAnimator.REVERSE; start()
            }
        }
        column.addView(foundTitle, matchWrap())
        found = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        column.addView(found, matchWrap())

        column.addView(text("Run  nirimote code  on your PC when you add it. Both devices must be on the same Wi-Fi.", 12.5f, Color.parseColor("#66EEF0FF")).apply {
            gravity = Gravity.CENTER
            setPadding(dp(12), dp(22), dp(12), 0)
        })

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

    // ------------------------------------------------------- saved PCs

    private fun row(title: String, subtitle: String, onClick: () -> Unit, onLong: (() -> Unit)? = null): View {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(12))
            background = withRipple(roundedRect(Color.parseColor("#1AFFFFFF"), dp(18).toFloat(), Color.parseColor("#22FFFFFF"), dp(1)))
            isClickable = true
            setOnClickListener { onClick() }
            if (onLong != null) setOnLongClickListener { onLong(); true }
        }
        row.addView(text(title, 16f, getColor(R.color.text), bold = true))
        row.addView(text(subtitle, 13f, getColor(R.color.muted)))
        return row
    }

    private fun refreshSaved() {
        val pcs = Prefs.pcs(this)
        savedTitle.visibility = if (pcs.isEmpty()) View.GONE else View.VISIBLE
        saved.removeAllViews()
        pcs.forEach { pc ->
            val lock = if (pc.tls) "Encrypted, certificate pinned" else "NOT encrypted"
            saved.addView(
                row(pc.name, "${pc.hostPort}  ·  $lock", onClick = { open(pc) }, onLong = { confirmRemove(pc) }),
                matchWrap().apply { bottomMargin = dp(8) },
            )
        }
        if (pcs.isNotEmpty()) {
            saved.addView(text("Tap to open. Press and hold to remove.", 12f, Color.parseColor("#66EEF0FF")).apply { setPadding(dp(4), 0, 0, dp(6)) })
        }
    }

    private fun confirmRemove(pc: Pc) {
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle("Remove ${pc.name}?")
            .setMessage("The phone forgets this PC, its pinned certificate and its access token. You can add it again later.")
            .setPositiveButton("Remove") { _, _ -> Prefs.remove(this, pc); refreshSaved() }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun open(pc: Pc) {
        Prefs.select(this, pc)
        startActivity(Intent(this, MainActivity::class.java))
        finish()
    }

    // ---------------------------------------------------------- discovery

    private fun addFound(name: String, hostPort: String) {
        if (!seen.add(hostPort)) return
        pulseAnim?.cancel()
        foundTitle.alpha = 1f
        foundTitle.text = "Nearby PCs"
        val row = row(name, hostPort, onClick = { input.setText(hostPort); attemptConnect() })
        row.alpha = 0f
        row.animate().alpha(1f).setDuration(400).start()
        found.addView(row, matchWrap().apply { bottomMargin = dp(8) })
    }

    // ------------------------------------------------------------ connect

    private fun attemptConnect() {
        if (checking) return
        val hostPort = Prefs.normalize(input.text.toString())
        if (hostPort == null) {
            status.setTextColor(Color.parseColor("#FB7185"))
            status.text = "Enter an address like 192.168.0.26:8765"
            return
        }
        checking = true
        status.setTextColor(getColor(R.color.muted))
        status.text = "Contacting $hostPort..."
        connect.isEnabled = false

        val host = hostPort.substringBeforeLast(':')
        val port = hostPort.substringAfterLast(':').toInt()
        thread(name = "nirimote-probe") {
            val probe = Tls.probe(host, port)
            val name = if (probe is Tls.Probe.Failed) null else agentName(host, port, probe)
            runOnUiThread {
                checking = false
                connect.isEnabled = true
                when {
                    probe is Tls.Probe.Failed -> fail("Could not reach $hostPort. Is the agent running, and are you on the same Wi-Fi? (${probe.reason})")
                    name == null -> fail("That address answered, but it is not a NiriMote agent.")
                    probe is Tls.Probe.Secure -> confirmCertificate(hostPort, name, probe.fingerprintHex)
                    else -> confirmPlain(hostPort, name)
                }
            }
        }
    }

    private fun fail(message: String) {
        status.setTextColor(Color.parseColor("#FB7185"))
        status.text = message
    }

    /** Asks the agent for its name, proving it is a NiriMote agent. Null if it is not one. */
    private fun agentName(host: String, port: Int, probe: Tls.Probe): String? = try {
        val pin = (probe as? Tls.Probe.Secure)?.let { Tls.fromHex(it.fingerprintHex) }
        val body = Tls.httpGet(host, port, "/api/info", probe is Tls.Probe.Secure, pin)
        val json = JSONObject(body ?: "")
        if (json.optString("app") == "nirimote") json.optString("name", "$host:$port").ifEmpty { "$host:$port" } else null
    } catch (_: Exception) {
        null
    }

    private fun confirmCertificate(hostPort: String, name: String, fingerprintHex: String) {
        val existing = Prefs.pcs(this).firstOrNull { it.hostPort == hostPort }
        val changed = existing?.pin != null && existing.pin != fingerprintHex

        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(8), dp(24), 0)
        }
        body.addView(text(
            if (changed) "WARNING: this PC's certificate is different from the one you approved before. If you did not reinstall the agent, someone may be intercepting your connection."
            else "Compare this fingerprint with the one your PC shows when you run  nirimote code.",
            14f, if (changed) Color.parseColor("#FB7185") else Color.parseColor("#CCEEF0FF"),
        ))
        body.addView(text(Tls.short(fingerprintHex), 24f, getColor(R.color.accent2), bold = true).apply {
            typeface = Typeface.MONOSPACE
            gravity = Gravity.CENTER
            setPadding(0, dp(18), 0, dp(14))
        })
        body.addView(text("Only continue if they match exactly.", 13f, Color.parseColor("#99EEF0FF")))

        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle(if (changed) "Certificate changed" else "Verify $name")
            .setView(body)
            .setPositiveButton(if (changed) "Trust the new one" else "They match") { _, _ ->
                if (changed) Prefs.setToken(this, existing!!, "")  // the old token belonged to the old identity
                save(Pc(name, hostPort, true, fingerprintHex))
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun confirmPlain(hostPort: String, name: String) {
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle("This PC is not encrypted")
            .setMessage("$name answers over plain HTTP. Anyone on your Wi-Fi could read what you do and steal your access.\n\nRestart the agent without --no-tls, or continue only on a network you trust.")
            .setPositiveButton("Connect anyway") { _, _ -> save(Pc(name, hostPort, false, null)) }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun save(pc: Pc) {
        Prefs.upsert(this, pc)
        open(pc)
    }

    companion object {
        const val EXTRA_CHANGE = "change_host"
        const val EXTRA_PREFILL = "prefill_host"
    }
}
