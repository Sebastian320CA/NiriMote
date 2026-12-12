package dev.nirimote.app

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.os.Build
import android.view.View
import android.view.WindowInsets

/** Small helpers shared by the native screens. */
fun Context.dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

fun roundedRect(
    color: Int,
    radiusPx: Float,
    strokeColor: Int? = null,
    strokePx: Int = 0,
): GradientDrawable = GradientDrawable().apply {
    setColor(color)
    cornerRadius = radiusPx
    if (strokeColor != null) setStroke(strokePx, strokeColor)
}

fun gradientRect(radiusPx: Float, start: Int, end: Int): GradientDrawable =
    GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, intArrayOf(start, end)).apply {
        cornerRadius = radiusPx
    }

fun withRipple(content: GradientDrawable): RippleDrawable =
    RippleDrawable(ColorStateList.valueOf(Color.argb(70, 255, 255, 255)), content, null)

/**
 * Edge-to-edge is enforced on Android 15, so screens that are not fully immersive
 * pad themselves by the system bars and the on-screen keyboard.
 */
@Suppress("DEPRECATION")
fun View.applySystemBarPadding() {
    setOnApplyWindowInsetsListener { view, insets ->
        if (Build.VERSION.SDK_INT >= 30) {
            val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            val ime = insets.getInsets(WindowInsets.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
        } else {
            view.setPadding(
                insets.systemWindowInsetLeft,
                insets.systemWindowInsetTop,
                insets.systemWindowInsetRight,
                insets.systemWindowInsetBottom,
            )
        }
        insets
    }
    requestApplyInsets()
}
