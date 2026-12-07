package com.rinzaki.babylog.navigation

import org.junit.Assert.assertEquals
import org.junit.Test

class AdaptivePageLayoutTest {
    @Test
    fun narrowScreensUseTheFullAvailableContentWidth() {
        assertEquals(320f, adaptivePageContentWidthDp(320f), 0f)
        assertEquals(600f, adaptivePageContentWidthDp(600f), 0f)
    }

    @Test
    fun wideScreensKeepReadingContentWithinAComfortableMaximumWidth() {
        assertEquals(760f, adaptivePageContentWidthDp(840f), 0f)
        assertEquals(760f, adaptivePageContentWidthDp(1200f), 0f)
    }

    @Test
    fun invalidNegativeWidthDoesNotProduceANegativeLayoutWidth() {
        assertEquals(0f, adaptivePageContentWidthDp(-1f), 0f)
    }
}
