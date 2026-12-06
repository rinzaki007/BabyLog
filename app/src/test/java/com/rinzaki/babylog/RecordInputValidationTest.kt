package com.rinzaki.babylog

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.assertThrows
import org.junit.Test

class RecordInputValidationTest {

    @Test
    fun feedingAmountIsRequiredExceptWhenBreastfeedingDurationIsProvided() {
        assertTrue(isFeedingAmountMissing("配方奶", "", ""))
        assertTrue(isFeedingAmountMissing("混合喂养", "", "15"))
        assertFalse(isFeedingAmountMissing("配方奶", "120", ""))
        assertFalse(isFeedingAmountMissing("混合喂养", "90", "15"))
        assertFalse(isFeedingAmountMissing("母乳", "", "15"))
        assertFalse(isFeedingAmountMissing("母乳", "60", ""))
    }

    @Test
    fun breastfeedingDurationIsRequiredOnlyWhenVolumeIsAlsoBlank() {
        assertTrue(isBreastMinutesMissing("母乳", "", ""))
        assertFalse(isBreastMinutesMissing("母乳", "60", ""))
        assertFalse(isBreastMinutesMissing("母乳", "", "10"))
        assertFalse(isBreastMinutesMissing("配方奶", "", ""))
        assertFalse(isBreastMinutesMissing("混合喂养", "", ""))
    }

    @Test
    fun diaperRecordRequiresUrineOrStool() {
        assertFalse(hasDiaperRecordSelection(false, false))
        assertTrue(hasDiaperRecordSelection(true, false))
        assertTrue(hasDiaperRecordSelection(false, true))
        assertTrue(hasDiaperRecordSelection(true, true))
    }

    @Test
    fun sleepDurationAcceptsInclusiveLimitsAndValuesInsideRange() {
        assertEquals(10, parseSleepDuration("10"))
        assertEquals(60, parseSleepDuration(" 60 "))
        assertEquals(720, parseSleepDuration("720"))
    }

    @Test
    fun sleepDurationInputShowsErrorsOnlyAfterNonBlankInvalidInput() {
        assertFalse(isSleepDurationInputInvalid(""))
        assertFalse(isSleepDurationInputInvalid(" "))
        assertFalse(isSleepDurationInputInvalid("10"))
        assertFalse(isSleepDurationInputInvalid("60"))
        assertFalse(isSleepDurationInputInvalid("720"))
        assertTrue(isSleepDurationInputInvalid("9"))
        assertTrue(isSleepDurationInputInvalid("721"))
    }

    @Test
    fun sleepDurationRejectsBlankMalformedAndOutOfRangeValues() {
        listOf("", " ", "abc", "9", "721", "-10", "10.5").forEach { raw ->
            assertThrows(IllegalArgumentException::class.java) {
                parseSleepDuration(raw)
            }
        }
    }

    @Test
    fun temperatureAcceptsDecimalValuesAndCommaDecimalSeparator() {
        assertEquals(36.8, parseTemperatureC("36.8"), 0.0001)
        assertEquals(37.2, parseTemperatureC("37,2"), 0.0001)
        assertEquals(30.0, parseTemperatureC("30"), 0.0001)
        assertEquals(45.0, parseTemperatureC("45"), 0.0001)
    }

    @Test
    fun temperatureInputShowsErrorsOnlyAfterNonBlankInvalidInput() {
        assertFalse(isTemperatureInputInvalid(""))
        assertFalse(isTemperatureInputInvalid(" "))
        assertFalse(isTemperatureInputInvalid("36.8"))
        assertFalse(isTemperatureInputInvalid("37,2"))
        assertTrue(isTemperatureInputInvalid("abc"))
        assertTrue(isTemperatureInputInvalid("29.9"))
        assertTrue(isTemperatureInputInvalid("45.1"))
        assertTrue(isTemperatureInputInvalid("37.2.1"))
    }

    @Test
    fun temperatureRejectsBlankMalformedAndOutOfRangeValues() {
        listOf("", " ", "abc", "29.9", "45.1", "-1", "37.2.1").forEach { raw ->
            assertThrows(IllegalArgumentException::class.java) { parseTemperatureC(raw) }
        }
    }

    @Test
    fun sleepDurationErrorExplainsAcceptedRange() {
        val error = assertThrows(IllegalArgumentException::class.java) {
            parseSleepDuration("0")
        }
        assertEquals("睡眠时长请输入 10–720 分钟", error.message)
    }
}
