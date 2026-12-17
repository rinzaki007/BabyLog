package com.rinzaki.babylog

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.temporal.ChronoUnit

/**
 * Counts completed calendar months for standards and age-stage calculations.
 * Human-readable age labels use actual days and weeks instead.
 */
internal fun growthCompletedMonths(birthDate: LocalDate, measuredDate: LocalDate): Long {
    if (measuredDate.isBefore(birthDate)) return 0L
    val calendarMonthDifference = (measuredDate.year - birthDate.year) * 12L +
        (measuredDate.monthValue - birthDate.monthValue)
    val candidateAnchor = birthDate.plusMonths(calendarMonthDifference)
    return if (measuredDate.isBefore(candidateAnchor)) {
        (calendarMonthDifference - 1).coerceAtLeast(0L)
    } else {
        calendarMonthDifference
    }
}

internal data class BabyAgeLabels(val dayLabel: String, val weekLabel: String)

/**
 * The birth date is day 0; each following local calendar date increments the day count.
 * Week age is the total day count divided into completed seven-day weeks and remaining days.
 */
internal fun babyAgeLabels(birthDate: LocalDate, referenceDate: LocalDate): BabyAgeLabels {
    if (referenceDate.isBefore(birthDate)) return BabyAgeLabels("出生前", "—")
    val days = ChronoUnit.DAYS.between(birthDate, referenceDate)
    val dayLabel = if (days == 0L) "出生当天" else "出生第 ${days} 天"
    return BabyAgeLabels(dayLabel, "${days / 7}周${days % 7}天")
}

internal fun babyAgeLabels(
    birthTime: Long,
    referenceDate: LocalDate,
    zone: ZoneId = ZoneId.systemDefault()
): BabyAgeLabels {
    val birthDate = Instant.ofEpochMilli(birthTime).atZone(zone).toLocalDate()
    return babyAgeLabels(birthDate, referenceDate)
}

internal fun growthMeasurementAgeLabel(
    birthTime: Long,
    measuredAt: Long,
    zone: ZoneId = ZoneId.systemDefault()
): String {
    val measuredDate = Instant.ofEpochMilli(measuredAt).atZone(zone).toLocalDate()
    val labels = babyAgeLabels(birthTime, measuredDate, zone)
    return if (labels.weekLabel == "—") labels.dayLabel else "${labels.dayLabel} · ${labels.weekLabel}"
}

internal fun birthCalendarDayNumber(
    birthTime: Long,
    referenceDate: LocalDate,
    zone: ZoneId = ZoneId.systemDefault()
): Long {
    val birthDate = Instant.ofEpochMilli(birthTime).atZone(zone).toLocalDate()
    if (referenceDate.isBefore(birthDate)) return 0L
    return ChronoUnit.DAYS.between(birthDate, referenceDate)
}

internal fun babyProfileAgeLabel(
    birthTime: Long,
    referenceDate: LocalDate,
    zone: ZoneId = ZoneId.systemDefault()
): String {
    val labels = babyAgeLabels(birthTime, referenceDate, zone)
    return if (labels.weekLabel == "—") labels.dayLabel else "${labels.dayLabel} · ${labels.weekLabel}"
}
