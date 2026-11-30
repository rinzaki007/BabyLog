package com.rinzaki.babylog

import org.junit.Assert.assertEquals
import org.junit.Test

class EventEditorMilkAmountTest {
    @Test
    fun adjustsMilkByOneMilliliterWithoutRounding() {
        assertEquals(89, adjustMilkAmount(90, -1, 300))
        assertEquals(91, adjustMilkAmount(90, 1, 300))
    }

    @Test
    fun supportsFiveMilliliterLongPressSteps() {
        assertEquals(85, adjustMilkAmount(90, -5, 300))
        assertEquals(95, adjustMilkAmount(90, 5, 300))
    }

    @Test
    fun clampsAtMinimumAndMaximum() {
        assertEquals(5, adjustMilkAmount(5, -5, 300))
        assertEquals(300, adjustMilkAmount(298, 5, 300))
    }

    @Test
    fun preservesExistingAmountsAboveCommonMaximum() {
        assertEquals(306, adjustMilkAmount(301, 5, 310))
    }
}
