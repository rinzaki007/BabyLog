package com.rinzaki.babylog

import java.time.LocalDate
import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Test

class GrowthMeasurementAgeTest {
    private val zone = ZoneId.of("Asia/Shanghai")
    private fun at(date: LocalDate) = date.atStartOfDay(zone).toInstant().toEpochMilli()
    private val birth = at(LocalDate.of(2026, 1, 15))

    @Test
    fun formatsAgeAsCalendarDaysAndCompletedWeeks() {
        assertEquals("出生当天 · 0周0天", growthMeasurementAgeLabel(birth, birth, zone))
        assertEquals("出生第 1 天 · 0周1天", growthMeasurementAgeLabel(birth, at(LocalDate.of(2026, 1, 16)), zone))
        assertEquals("出生第 14 天 · 2周0天", growthMeasurementAgeLabel(birth, at(LocalDate.of(2026, 1, 29)), zone))
        assertEquals("出生第 31 天 · 4周3天", growthMeasurementAgeLabel(birth, at(LocalDate.of(2026, 2, 15)), zone))
        assertEquals("出生第 34 天 · 4周6天", growthMeasurementAgeLabel(birth, at(LocalDate.of(2026, 2, 18)), zone))
    }

    @Test
    fun monthLengthDoesNotAffectDayAndWeekAge() {
        val monthEndBirth = at(LocalDate.of(2026, 1, 31))
        assertEquals("出生第 27 天 · 3周6天", growthMeasurementAgeLabel(monthEndBirth, at(LocalDate.of(2026, 2, 27)), zone))
        assertEquals("出生第 28 天 · 4周0天", growthMeasurementAgeLabel(monthEndBirth, at(LocalDate.of(2026, 2, 28)), zone))
        assertEquals("出生第 59 天 · 8周3天", growthMeasurementAgeLabel(monthEndBirth, at(LocalDate.of(2026, 3, 31)), zone))
    }

    @Test
    fun countsCalendarDaysStartingTheDayAfterBirthRegardlessOfBirthTime() {
        val lateBirth = LocalDate.of(2026, 11, 9).atTime(22, 0).atZone(zone).toInstant().toEpochMilli()
        assertEquals(0L, birthCalendarDayNumber(lateBirth, LocalDate.of(2026, 11, 9), zone))
        assertEquals(1L, birthCalendarDayNumber(lateBirth, LocalDate.of(2026, 11, 10), zone))
        assertEquals(21L, birthCalendarDayNumber(lateBirth, LocalDate.of(2026, 11, 30), zone))
        assertEquals(28L, birthCalendarDayNumber(lateBirth, LocalDate.of(2026, 12, 7), zone))
        assertEquals(0L, birthCalendarDayNumber(lateBirth, LocalDate.of(2026, 11, 8), zone))
    }

    @Test
    fun homeProfileAndGrowthLabelsShareTheSameDayAndWeekConvention() {
        val lateBirth = LocalDate.of(2026, 11, 9).atTime(22, 0).atZone(zone).toInstant().toEpochMilli()
        val labels = babyAgeLabels(lateBirth, LocalDate.of(2026, 12, 17), zone)
        assertEquals("出生第 38 天", labels.dayLabel)
        assertEquals("5周3天", labels.weekLabel)
        assertEquals("出生第 38 天 · 5周3天", babyProfileAgeLabel(lateBirth, LocalDate.of(2026, 12, 17), zone))
    }

    @Test
    fun identifiesDatesBeforeBirth() {
        assertEquals("出生前", growthMeasurementAgeLabel(birth, at(LocalDate.of(2026, 1, 14)), zone))
        assertEquals(BabyAgeLabels("出生前", "—"), babyAgeLabels(LocalDate.of(2026, 1, 15), LocalDate.of(2026, 1, 14)))
    }
}
