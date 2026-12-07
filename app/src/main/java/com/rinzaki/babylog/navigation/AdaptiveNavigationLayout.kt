package com.rinzaki.babylog.navigation

internal const val NAVIGATION_BAR_BASE_HEIGHT_DP = 80f
internal const val NAVIGATION_BAR_EXTRA_HEIGHT_AT_LARGE_TEXT_DP = 24f
internal const val NAVIGATION_BAR_MAX_HEIGHT_DP = 112f

internal fun adaptiveNavigationBarHeightDp(fontScale: Float): Float {
    val normalizedFontScale = fontScale.takeIf { it.isFinite() }?.coerceAtLeast(1f) ?: 1f
    return (NAVIGATION_BAR_BASE_HEIGHT_DP +
        (normalizedFontScale - 1f) * NAVIGATION_BAR_EXTRA_HEIGHT_AT_LARGE_TEXT_DP)
        .coerceAtMost(NAVIGATION_BAR_MAX_HEIGHT_DP)
}

internal fun recordTypePickerColumnCount(availableWidthDp: Float, fontScale: Float): Int =
    if (availableWidthDp < 360f || !fontScale.isFinite() || fontScale >= 1.3f) 1 else 2
