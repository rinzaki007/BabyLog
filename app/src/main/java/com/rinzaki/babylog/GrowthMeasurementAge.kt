package com.rinzaki.babylog

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.temporal.ChronoUnit

/**
 * Counts completed calendar months, using the same month-end clamping as LocalDate.plusMonths.
 * Dates before birth are clamped to zero for age-stage filtering.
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

/**
 * Formats the baby's completed age on a measurement date.
 * Uses calendar months rather than an average 30-day month.
 */
internal fun growthMeasurementAgeLabel(
    birthTime: Long,
    measuredAt: Long,
    zone: ZoneId = ZoneId.systemDefault()
): String {
    val birthDate = Instant.ofEpochMilli(birthTime).atZone(zone).toLocalDate()
    val measuredDate = Instant.ofEpochMilli(measuredAt).atZone(zone).toLocalDate()
    if (measuredDate.isBefore(birthDate)) return "出生前"

    val months = growthCompletedMonths(birthDate, measuredDate)
    val monthAnchor = birthDate.plusMonths(months)
    val days = ChronoUnit.DAYS.between(monthAnchor, measuredDate)

    return when {
        months == 0L && days == 0L -> "出生当天"
        months == 0L -> "${days}天"
        days == 0L -> "${months}个月"
        else -> "${months}个月${days}天"
    }
}


/**
 * Returns completed calendar days since the birth date.
 * The birth date itself is day 0; the following calendar date is day 1.
 * This uses local calendar dates, regardless of the time of birth.
 */
internal fun birthCalendarDayNumber(
    birthTime: Long,
    referenceDate: LocalDate,
    zone: ZoneId = ZoneId.systemDefault()
): Long {
    val birthDate = Instant.ofEpochMilli(birthTime).atZone(zone).toLocalDate()
    if (referenceDate.isBefore(birthDate)) return 0L
    return ChronoUnit.DAYS.between(birthDate, referenceDate)
}


/**
 * Formats the age shown on the home profile card.
 * Keep day numbering before the first completed calendar month, then show
 * completed calendar months plus the remaining calendar days.
 */
internal fun babyProfileAgeLabel(
    birthTime: Long,
    referenceDate: LocalDate,
    zone: ZoneId = ZoneId.systemDefault()
): String {
    val birthDate = Instant.ofEpochMilli(birthTime).atZone(zone).toLocalDate()
    if (referenceDate.isBefore(birthDate)) return "出生前"

    val months = growthCompletedMonths(birthDate, referenceDate)
    if (months == 0L) {
        return "第 ${birthCalendarDayNumber(birthTime, referenceDate, zone)} 天"
    }

    val measuredAt = referenceDate.atStartOfDay(zone).toInstant().toEpochMilli()
    return growthMeasurementAgeLabel(birthTime, measuredAt, zone)
}
