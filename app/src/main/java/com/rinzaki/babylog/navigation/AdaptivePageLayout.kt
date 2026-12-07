package com.rinzaki.babylog.navigation

internal const val ADAPTIVE_PAGE_CONTENT_MAX_WIDTH_DP = 760f

internal fun adaptivePageContentWidthDp(availableWidthDp: Float): Float =
    availableWidthDp.coerceAtLeast(0f).coerceAtMost(ADAPTIVE_PAGE_CONTENT_MAX_WIDTH_DP)
