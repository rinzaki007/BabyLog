package com.rinzaki.babylog

import org.junit.Assert.assertEquals
import org.junit.Test

class EventEditorMilkAmountTest {
    @Test
    fun sanitizesDirectMilkAmountInputToDigitsAndFourCharacters() {
        assertEquals("90", sanitizeMilkAmountInput("90"))
        assertEquals("105", sanitizeMilkAmountInput("1a0.5"))
        assertEquals("1000", sanitizeMilkAmountInput("10000"))
        assertEquals("", sanitizeMilkAmountInput(""))
    }

    @Test
    fun validatesMilkAmountAsTheUserTypes() {
        assertEquals(false, isMilkAmountInputInvalid(""))
        assertEquals(false, isMilkAmountInputInvalid("1"))
        assertEquals(false, isMilkAmountInputInvalid("1000"))
        assertEquals(true, isMilkAmountInputInvalid("0"))
        assertEquals(true, isMilkAmountInputInvalid("1001"))
    }

    @Test
    fun requiresAtLeastOneDiaperCareSelection() {
        assertEquals(false, isDiaperSelectionInvalid(true, false))
        assertEquals(false, isDiaperSelectionInvalid(false, true))
        assertEquals(false, isDiaperSelectionInvalid(true, true))
        assertEquals(true, isDiaperSelectionInvalid(false, false))
    }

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
    fun adjustsSleepDurationByOneMinuteAndSupportsLongPressSteps() {
        assertEquals(59, adjustSleepDuration(60, -1))
        assertEquals(61, adjustSleepDuration(60, 1))
        assertEquals(55, adjustSleepDuration(60, -5))
        assertEquals(65, adjustSleepDuration(60, 5))
    }

    @Test
    fun clampsSleepDurationToTenMinutesThroughTwelveHours() {
        assertEquals(10, adjustSleepDuration(10, -5))
        assertEquals(720, adjustSleepDuration(718, 5))
    }

    @Test
    fun preservesExistingAmountsAboveCommonMaximum() {
        assertEquals(306, adjustMilkAmount(301, 5, 310))
    }
}
