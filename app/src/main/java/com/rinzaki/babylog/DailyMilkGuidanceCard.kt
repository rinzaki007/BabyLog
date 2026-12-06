package com.rinziaki.babylog

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Modifier
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import java.time.ZoneId

@Composable
internal fun DailyMilkGuidanceCard(
    birthTime: Long,
    selectedDate: LocalDate,
    dailyMilkMl: Float
) {
    val guidance = remember(birthTime, selectedDate) {
        dailyMilkGuidanceForDate(birthTime, selectedDate)
    } ?: return
    val ageMonths = remember(birthTime, selectedDate) {
        val birthDate = java.time.Instant.ofEpochMilli(birthTime)
            .atZone(ZoneId.systemDefault()).toLocalDate()
        java.time.temporal.ChronoUnit.MONTHS.between(birthDate, selectedDate).toInt()
    }
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.55f))
    ) {
        Column(
            Modifier.fillMaxWidth().padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(5.dp)
        ) {
            Text("中国婴幼儿奶量参考", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
            Text(
                if (guidance.isExactAssessmentAge) {
                    "${guidance.assessmentAgeMonths}月龄评估参考：${guidance.minimumMl}–${guidance.maximumMl} ml / 日"
                } else {
                    "当前约${ageMonths}月龄；下一个评估节点（${guidance.assessmentAgeMonths}月龄）参考：${guidance.minimumMl}–${guidance.maximumMl} ml / 日"
                },
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSecondaryContainer,
                fontWeight = FontWeight.SemiBold
            )
            if (guidance.isExactAssessmentAge) {
                val comparison = when {
                    dailyMilkMl < guidance.minimumMl -> "低于该月龄参考范围"
                    dailyMilkMl > guidance.maximumMl -> "高于该月龄参考范围"
                    else -> "处于该月龄参考范围内"
                }
                Text(
                    "当日记录：${dailyMilkMl.toInt()} ml · $comparison",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSecondaryContainer
                )
            } else {
                Text(
                    "所选日期尚未到达该评估月龄，不直接判定高低，也不对未发布的月龄数值进行插值。",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSecondaryContainer
                )
            }
            Text(
                "来源：国家卫生健康委《婴幼儿营养喂养评估服务指南（试行）》。适用于指南列出的评估月龄；个体应结合生长情况和专业建议判断。",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.8f)
            )
        }
    }
}
