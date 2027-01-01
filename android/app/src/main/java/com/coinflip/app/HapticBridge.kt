package com.coinflip.app

import android.content.Context
import android.media.AudioAttributes
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.VibrationAttributes
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.webkit.JavascriptInterface

/** 网页侧的 window.CoinHost：按撞击强度驱动马达，并转发状态栏图标的深浅。 */
class HapticBridge(context: Context, private val onLightIcons: (Boolean) -> Unit) {
    private val vibrator: Vibrator = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
        context.getSystemService(VibratorManager::class.java).defaultVibrator
    } else {
        @Suppress("DEPRECATION")
        context.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
    }

    private val rich = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R &&
        vibrator.areAllPrimitivesSupported(
            VibrationEffect.Composition.PRIMITIVE_CLICK,
            VibrationEffect.Composition.PRIMITIVE_TICK,
        )
    private val graded = vibrator.hasAmplitudeControl()

    // 系统震动调用要跨进程，放到独立线程，撞击密集时不会拖住画面
    private val worker = Handler(HandlerThread("haptics").apply { start() }.looper)

    /** strength 取 0~1 */
    @JavascriptInterface
    fun impact(strength: Float) {
        val s = if (strength.isFinite()) strength.coerceIn(0.05f, 1f) else return
        worker.post {
            if (rich && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                play(
                    VibrationEffect.startComposition()
                        .addPrimitive(VibrationEffect.Composition.PRIMITIVE_CLICK, s)
                        .compose(),
                )
            } else {
                val amplitude = if (graded) (40 + 215 * s).toInt() else VibrationEffect.DEFAULT_AMPLITUDE
                play(VibrationEffect.createOneShot((8 + 14 * s).toLong(), amplitude))
            }
        }
    }

    @JavascriptInterface
    fun tick() {
        worker.post {
            if (rich && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                play(
                    VibrationEffect.startComposition()
                        .addPrimitive(VibrationEffect.Composition.PRIMITIVE_TICK, 0.6f)
                        .compose(),
                )
            } else {
                play(VibrationEffect.createOneShot(6, if (graded) 70 else VibrationEffect.DEFAULT_AMPLITUDE))
            }
        }
    }

    @JavascriptInterface
    fun ready() = Unit

    /** 状态栏背后是深色画面时换成浅色图标 */
    @JavascriptInterface
    fun lightIcons(on: Boolean) = onLightIcons(on)

    /** 归类为游戏内容的震动，由应用自己的开关控制，不跟随系统的“触摸反馈”开关 */
    private fun play(effect: VibrationEffect) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            vibrator.vibrate(effect, VibrationAttributes.createForUsage(VibrationAttributes.USAGE_MEDIA))
        } else {
            @Suppress("DEPRECATION")
            vibrator.vibrate(effect, AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_GAME).build())
        }
    }
}
