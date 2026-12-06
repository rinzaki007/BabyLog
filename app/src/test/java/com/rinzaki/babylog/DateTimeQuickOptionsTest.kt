package com.rinzaki.babylog

import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDateTime

class DateTimeQuickOptionsTest {
    @Test
    fun providesCommonRelativeTimesFromTheCurrentMoment() {
        val now = LocalDateTime.of(2026, 12, 5, 15, 8, 30)

        val options = dateTimeQuickOptions(now)

        assertEquals(
            listOf("现在", "5分钟前", "15分钟前", "30分钟前", "1小时前"),
            options.map { it.first }
        )
        assertEquals(now.withSecond(0).withNano(0), options[0].second)
        assertEquals(now.withSecond(0).withNano(0).minusMinutes(5), options[1].second)
        assertEquals(now.withSecond(0).withNano(0).minusMinutes(15), options[2].second)
        assertEquals(now.withSecond(0).withNano(0).minusMinutes(30), options[3].second)
        assertEquals(now.withSecond(0).withNano(0).minusHours(1), options[4].second)
    }

    @Test
    fun relativeQuickTimesCanCrossMidnightWithoutLosingTheDate() {
        val now = LocalDateTime.of(2026, 12, 5, 0, 3)

        val fifteenMinutesAgo = dateTimeQuickOptions(now)[2].second

        assertEquals(LocalDateTime.of(2026, 12, 4, 23, 48), fifteenMinutesAgo)
    }
}
