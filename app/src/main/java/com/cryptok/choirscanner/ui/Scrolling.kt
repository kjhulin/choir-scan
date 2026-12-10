package com.cryptok.choirscanner.ui

import androidx.compose.animation.core.AnimationState
import androidx.compose.animation.core.animateDecay
import androidx.compose.animation.rememberSplineBasedDecay
import androidx.compose.foundation.gestures.FlingBehavior
import androidx.compose.foundation.gestures.ScrollScope
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import kotlin.math.abs

/**
 * A fling that stops once it has slowed to a crawl, instead of creeping on for most of a second.
 *
 * While a scroll is still moving, Compose spends the next tap on stopping it, so a chip or button tapped
 * just after a fling "didn't take" even though the page looked still. Cutting off the slow tail makes the
 * first tap after scrolling land.
 */
@Composable
fun rememberQuickStopFling(): FlingBehavior {
    val decay = rememberSplineBasedDecay<Float>()
    val stop = with(LocalDensity.current) { 120.dp.toPx() } // per second: about a finger's width per 1/3 s
    return remember(decay, stop) {
        object : FlingBehavior {
            override suspend fun ScrollScope.performFling(initialVelocity: Float): Float {
                if (abs(initialVelocity) <= stop) return 0f
                var left = initialVelocity
                var last = 0f
                AnimationState(0f, initialVelocity).animateDecay(decay) {
                    val delta = value - last
                    val used = scrollBy(delta)
                    last = value
                    left = velocity
                    when {
                        abs(delta - used) > 0.5f -> cancelAnimation() // hit the end: pass the rest on
                        abs(velocity) < stop -> { left = 0f; cancelAnimation() }
                    }
                }
                return left
            }
        }
    }
}
