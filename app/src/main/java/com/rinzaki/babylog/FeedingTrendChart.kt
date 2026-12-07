package com.rinzaki.babylog

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.data.BabyEntity
import com.rinzaki.babylog.data.BabyEventEntity
import java.time.LocalDate
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

@Composable
internal fun FeedingTrendChart(
    baby: BabyEntity,
    events: List<BabyEventEntity>
) {
    val today = LocalDate.now()
    val zone = remember { ZoneId.systemDefault() }
    val days = dailyTrendVisibleDays(7, baby.birthTime, today, zone)
    val birthDate = remember(baby.birthTime, zone) {
        Instant.ofEpochMilli(baby.birthTime).atZone(zone).toLocalDate()
    }
    val ageMonths = ChronoUnit.MONTHS.between(birthDate, today).toInt().coerceAtLeast(0)
    val milkGuidance = remember(baby.birthTime, today, zone) {
        dailyMilkGuidanceForDate(baby.birthTime, today, zone)
    }
    val points = remember(events, days, today, zone) {
        dailyTrendPoints(
            events = events.filter { it.eventType == "FEEDING" },
            metric = "喂养奶量",
            days = days,
            today = today,
            zone = zone
        )
    }
    val maximum = points.maxOfOrNull { it.value }?.coerceAtLeast(1f) ?: 1f
    val barColor = MaterialTheme.colorScheme.primary
    val emptyColor = MaterialTheme.colorScheme.surfaceVariant
    Card(shape = RoundedCornerShape(22.dp)) {
        Column(
            Modifier.fillMaxWidth().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("喂养趋势", style = MaterialTheme.typography.titleMedium)
                Text(
                    "每日奶量 · 最近 $days 天",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            Surface(
                color = MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.52f),
                shape = RoundedCornerShape(14.dp)
            ) {
                Column(
                    Modifier.fillMaxWidth().padding(horizontal = 11.dp, vertical = 9.dp),
                    verticalArrangement = Arrangement.spacedBy(3.dp)
                ) {
                    Text(
                        "中国婴幼儿月龄奶量参考",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                        fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold
                    )
                    Text(
                        milkGuidance?.let { guidance ->
                            if (guidance.isExactAssessmentAge) {
                                "${guidance.assessmentAgeMonths}月龄评估节点参考：${guidance.minimumMl}–${guidance.maximumMl} ml / 日"
                            } else {
                                "当前约${ageMonths}月龄；下一个评估节点（${guidance.assessmentAgeMonths}月龄）：${guidance.minimumMl}–${guidance.maximumMl} ml / 日"
                            }
                        } ?: "当前月龄超出指南列出的奶量评估节点范围（至24月龄），不作外推。",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                        fontWeight = androidx.compose.ui.text.font.FontWeight.Medium
                    )
                    Text(
                        "来源：国家卫生健康委《婴幼儿营养喂养评估服务指南（试行）》。仅供评估参考，不是每日硬性目标；非评估月龄不插值。",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.82f)
                    )
                }
            }
            if (points.all { it.observationCount == 0 }) {
                Text(
                    "记录喂养后，这里会显示每天的奶量变化",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            } else {
                Row(
                    Modifier.fillMaxWidth().height(154.dp),
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalAlignment = Alignment.Bottom
                ) {
                    points.forEach { point ->
                        Column(
                            Modifier.weight(1f).height(154.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Bottom
                        ) {
                            Text(
                                if (point.observationCount > 0) "${point.value.toInt()} ml" else "—",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1
                            )
                            Box(
                                Modifier.fillMaxWidth(0.72f)
                                    .height(
                                        (if (point.value > 0f) {
                                            (point.value / maximum * 88f).coerceAtLeast(5f)
                                        } else 3f).dp
                                    )
                                    .clip(RoundedCornerShape(topStart = 5.dp, topEnd = 5.dp))
                                    .background(if (point.observationCount > 0) barColor else emptyColor)
                            )
                            Text(
                                point.date.format(DateTimeFormatter.ofPattern("M/d", Locale.CHINA)),
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1
                            )
                        }
                    }
                }
            }
        }
    }
}
