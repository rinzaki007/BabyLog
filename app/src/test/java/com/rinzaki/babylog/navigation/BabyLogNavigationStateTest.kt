package com.rinzaki.babylog.navigation

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class BabyLogNavigationStateTest {
    @Test
    fun everyPrimaryPageIndexResolvesToItsStableDestination() {
        assertEquals(
            BabyLogDestination.entries,
            BabyLogDestination.entries.indices.mapNotNull(::destinationForPageIndex)
        )
    }

    @Test
    fun invalidPagerIndicesDoNotChangeNavigationDestination() {
        assertNull(destinationForPageIndex(-1))
        assertNull(destinationForPageIndex(BabyLogDestination.entries.size))
    }
}
