package com.rinzaki.babylog

import com.rinzaki.babylog.data.BabyEntity
import com.rinzaki.babylog.data.BabyEventEntity
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneId

class GrowthReportDataTest {
    private val zone = ZoneId.of("Asia/Shanghai")
    private val now = LocalDate.of(2026, 11, 19).atStartOfDay(zone).toInstant().toEpochMilli()
    private val baby = BabyEntity(
        id = "baby-1",
        familyId = "family-1",
        displayName = "小宝",
        birthTime = LocalDate.of(2026, 1, 19).atStartOfDay(zone).toInstant().toEpochMilli(),
        createdAt = now,
        updatedAt = now,
        sex = "未设置",
        birthWeightGrams = 3200,
        birthLengthCm = 50.0,
        birthHeadCircumferenceCm = null
    )

    private fun event(
        id: String,
        type: String,
        payload: String,
        occurredAt: Long = now,
        babyId: String = baby.id,
        deletedAt: Long? = null
    ) = BabyEventEntity(id, babyId, type, occurredAt, payload, null, now, deletedAt = deletedAt)

    @Test
    fun reportIncludesBirthDataAndValidGrowthMeasurements() {
        val report = buildGrowthReportData(
            baby,
            listOf(event("growth", "GROWTH", """{"weightGrams":6500,"lengthCm":63.5}""")),
            now,
            zone
        )

        assertEquals("出生第 304 天 · 43周3天", report.ageLabel)
        assertEquals(2, report.growthMeasurements.size)
        assertTrue(report.growthMeasurements.first().isBirthMeasurement)
        assertEquals(3.2, report.growthMeasurements.first().weightKg!!, 0.001)
        assertEquals("出生当天 · 0周0天", report.growthMeasurements.first().ageLabel)
        assertEquals(6.5, report.growthMeasurements.last().weightKg!!, 0.001)
        assertEquals("出生第 304 天 · 43周3天", report.growthMeasurements.last().ageLabel)
        assertEquals(1, report.eventCount)
    }

    @Test
    fun reportAgeUsesCompletedCalendarMonthsForMonthEndBirthdays() {
        val monthEndBaby = baby.copy(
            birthTime = LocalDate.of(2026, 1, 31).atStartOfDay(zone).toInstant().toEpochMilli()
        )
        val beforeFirstCompletedMonth = buildGrowthReportData(
            monthEndBaby,
            emptyList(),
            LocalDate.of(2026, 2, 27).atStartOfDay(zone).toInstant().toEpochMilli(),
            zone
        )
        val onFirstCompletedMonth = buildGrowthReportData(
            monthEndBaby,
            emptyList(),
            LocalDate.of(2026, 2, 28).atStartOfDay(zone).toInstant().toEpochMilli(),
            zone
        )

        assertEquals("出生第 27 天 · 3周6天", beforeFirstCompletedMonth.ageLabel)
        assertEquals("出生第 28 天 · 4周0天", onFirstCompletedMonth.ageLabel)
    }

    @Test
    fun reportExcludesDeletedFutureAndOtherBabyEvents() {
        val report = buildGrowthReportData(
            baby,
            listOf(
                event("valid", "FEEDING", """{"amountMl":120}"""),
                event("deleted", "FEEDING", """{"amountMl":200}""", deletedAt = now),
                event("future", "FEEDING", """{"amountMl":300}""", occurredAt = now + 60_000),
                event("other", "FEEDING", """{"amountMl":400}""", babyId = "baby-2")
            ),
            now,
            zone
        )

        assertEquals(1, report.eventCount)
        assertEquals(120, report.recordedMilkMl)
        assertEquals(1, report.feedingCount)
    }

    @Test
    fun reportKeepsMissingHistoricalFieldsUnspecified() {
        val report = buildGrowthReportData(
            baby.copy(birthWeightGrams = null, birthLengthCm = null),
            listOf(event("old", "GROWTH", """{"weightGrams":0,"lengthCm":-1}""")),
            now,
            zone
        )

        assertTrue(report.growthMeasurements.isEmpty())
        assertEquals(0, report.recordedMilkMl)
        assertFalse(report.sex.isBlank())
    }

    @Test
    fun reportSummarizesDailyCareMilestonesAndFood() {
        val report = buildGrowthReportData(
            baby,
            listOf(
                event("feed", "FEEDING", """{"amountMl":100,"breastMinutes":10}"""),
                event("sleep", "SLEEP", """{"durationMinutes":90}"""),
                event("food", "SOLID_FOOD", """{"foodName":"米粉","foodStage":"首次尝试","foodReaction":"未见明显异常"}"""),
                event("mile", "MILESTONE", """{"milestoneTitle":"第一次翻身","category":"大运动"}"""),
                event("vaccine", "VACCINE", """{"vaccineName":"疫苗A"}"""),
                event("temperature", "TEMPERATURE", """{"temperatureC":36.8,"measurementMethod":"腋温"}""")
            ),
            now,
            zone
        )

        assertEquals(100, report.recordedMilkMl)
        assertEquals(10, report.breastfeedingMinutes)
        assertEquals(90, report.sleepMinutes)
        assertEquals(1, report.solidFoodCount)
        assertEquals(1, report.vaccineCount)
        assertEquals(1, report.temperatureCount)
        assertEquals("第一次翻身", report.milestones.first().title)
        assertEquals("出生第 304 天 · 43周3天", report.milestones.first().ageLabel)
        assertTrue(report.foodExploration.any { it.contains("米粉") && it.contains("首次") && it.contains("最近") && it.contains("出生第 304 天 · 43周3天") })
        assertEquals("出生第 304 天 · 43周3天", report.recentRecords.first { it.title == "成长里程碑" }.ageLabel)
    }
    @Test
    fun reportBuildsMonthlyReviewsFromActualActiveEventsAndMeasurements() {
        fun at(year: Int, month: Int, day: Int) =
            LocalDate.of(year, month, day).atStartOfDay(zone).toInstant().toEpochMilli()
        val january = at(2026, 1, 25)
        val march = at(2026, 3, 5)
        val report = buildGrowthReportData(
            baby,
            listOf(
                event("feed-1", "FEEDING", """{"amountMl":90}""", occurredAt = january),
                event("feed-2", "FEEDING", """{"amountMl":120}""", occurredAt = january + 60_000),
                event("sleep", "SLEEP", """{"durationMinutes":75}""", occurredAt = january),
                event("diaper", "DIAPER", """{"urine":true}""", occurredAt = march),
                event("growth", "GROWTH", """{"weightGrams":5200}""", occurredAt = march),
                event("milestone", "MILESTONE", """{"milestoneTitle":"抬头"}""", occurredAt = march),
                event("supplement", "SUPPLEMENT", """{"supplementName":"维生素D"}""", occurredAt = march),
                event("vaccine", "VACCINE", """{"vaccineName":"疫苗A"}""", occurredAt = march),
                event("temperature", "TEMPERATURE", """{"temperatureC":36.8}""", occurredAt = march),
                event("deleted", "FEEDING", """{"amountMl":500}""", occurredAt = march, deletedAt = now),
                event("future", "FEEDING", """{"amountMl":600}""", occurredAt = now + 60_000)
            ),
            now,
            zone
        )
        val januarySummary = report.periodSummaries.first { it.periodLabel == "2026年1月" }
        val marchSummary = report.periodSummaries.first { it.periodLabel == "2026年3月" }

        assertEquals(listOf("2026年1月", "2026年3月"), report.periodSummaries.map { it.periodLabel })
        assertEquals(3, januarySummary.eventCount)
        assertEquals(2, januarySummary.feedingCount)
        assertEquals(210, januarySummary.recordedMilkMl)
        assertEquals(75, januarySummary.sleepMinutes)
        assertEquals(1, marchSummary.diaperCount)
        assertEquals(1, marchSummary.milestoneCount)
        assertEquals(1, marchSummary.growthMeasurementCount)
        assertEquals(1, marchSummary.supplementCount)
        assertEquals(1, marchSummary.vaccineCount)
        assertEquals(1, marchSummary.temperatureCount)
    }

    @Test
    fun reportKeepsAllFoodExplorationEntriesBeyondThirtyItems() {
        val foodEvents = (1..35).map { index ->
            event(
                "food-$index",
                "SOLID_FOOD",
                """{"foodName":"食材$index","foodCategory":"蔬菜","foodStage":"首次尝试","foodReaction":"待观察"}""",
                occurredAt = now - index * 60_000L
            )
        }

        val report = buildGrowthReportData(baby, foodEvents, now, zone)

        assertEquals(35, report.foodExploration.size)
        assertTrue(report.foodExploration.any { it.contains("食材1 ·") })
        assertTrue(report.foodExploration.any { it.contains("食材35 ·") })
    }

    @Test
    fun recentRecordsDescribeTemperatureValueAndMeasurementMethod() {
        val report = buildGrowthReportData(
            baby,
            listOf(
                event("temperature", "TEMPERATURE", """{"temperatureC":36.8,"measurementMethod":"腋温"}"""),
                event("invalid-temperature", "TEMPERATURE", """{"temperatureC":-1}""", occurredAt = now - 60_000)
            ),
            now,
            zone
        )

        val latest = report.recentRecords.first()
        assertEquals("体温记录", latest.title)
        assertEquals("36.8 ℃ · 腋温", latest.detail)
        assertEquals("体温记录", report.recentRecords.last().detail)
    }
}
