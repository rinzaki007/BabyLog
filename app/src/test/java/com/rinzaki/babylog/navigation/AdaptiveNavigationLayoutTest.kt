package com.rinzaki.babylog.navigation

import org.junit.Assert.assertEquals
import org.junit.Test

class AdaptiveNavigationLayoutTest {
    @Test
    fun navigationBarKeepsItsStandardHeightAtDefaultFontScale() {
        assertEquals(80f, adaptiveNavigationBarHeightDp(1f), 0f)
        assertEquals(80f, adaptiveNavigationBarHeightDp(0.85f), 0f)
    }

    @Test
    fun navigationBarGrowsForLargeSystemTextWithoutGrowingUnbounded() {
        assertEquals(92f, adaptiveNavigationBarHeightDp(1.5f), 0f)
        assertEquals(104f, adaptiveNavigationBarHeightDp(2f), 0f)
        assertEquals(112f, adaptiveNavigationBarHeightDp(3f), 0f)
    }

    @Test
    fun invalidFontScaleFallsBackToTheStandardNavigationHeight() {
        assertEquals(80f, adaptiveNavigationBarHeightDp(Float.NaN), 0f)
        assertEquals(80f, adaptiveNavigationBarHeightDp(Float.POSITIVE_INFINITY), 0f)
    }

    @Test
    fun recordTypePickerUsesOneColumnWhenSpaceOrTextScaleIsConstrained() {
        assertEquals(1, recordTypePickerColumnCount(320f, 1f))
        assertEquals(1, recordTypePickerColumnCount(392f, 1.5f))
        assertEquals(1, recordTypePickerColumnCount(392f, Float.NaN))
    }

    @Test
    fun recordTypePickerKeepsTwoColumnsWhenThereIsRoom() {
        assertEquals(2, recordTypePickerColumnCount(392f, 1f))
        assertEquals(2, recordTypePickerColumnCount(360f, 1.2f))
    }
}
