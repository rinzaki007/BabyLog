package com.rinziaki.babylog

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.util.Locale

internal enum class LegendMark { SOLID_LINE, DASHED_LINE, BAND }

@Composable
internal fun GrowthChartLegendItem(label: String, color: androidx.compose.ui.graphics.Color, mark: LegendMark) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        Canvas(Modifier.width(22.dp).height(12.dp)) {
            when (mark) {
                LegendMark.SOLID_LINE -> drawLine(
                    color, Offset(0f, size.height / 2f), Offset(size.width, size.height / 2f),
                    strokeWidth = 2.dp.toPx(), cap = androidx.compose.ui.graphics.StrokeCap.Round
                )
                LegendMark.DASHED_LINE -> {
                    val y = size.height / 2f
                    val dash = 4.dp.toPx()
                    var x = 0f
                    while (x < size.width) {
                        drawLine(color, Offset(x, y), Offset((x + dash * 0.55f).coerceAtMost(size.width), y), strokeWidth = 2.dp.toPx())
                        x += dash
                    }
                }
                LegendMark.BAND -> drawRoundRect(
                    color = color,
                    topLeft = Offset(0f, size.height * 0.2f),
                    size = androidx.compose.ui.geometry.Size(size.width, size.height * 0.6f),
                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(3.dp.toPx())
                )
            }
        }
        Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
internal fun GrowthPercentileGuideCard(
    reference: GrowthPercentiles,
    measuredValue: Float,
    unit: String,
    expanded: Boolean,
    onToggleExpanded: () -> Unit
) {
    val markers = listOf(
        Triple("较低位置", "参考线", reference.p25),
        Triple("中间位置", "参考中间值", reference.p50),
        Triple("较高位置", "参考线", reference.p75)
    )
    val difference = measuredValue - reference.p50
    val differenceLabel = when {
        difference > 0.0001f -> "高于"
        difference < -0.0001f -> "低于"
        else -> "接近"
    }
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
    ) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("和同月龄宝宝相比，怎么看？", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
            Text(
                "这里是把宝宝和相同性别、相同月龄的参考人群作比较。它描述的是相对位置，不是成绩排名。",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                markers.forEach { (code, description, value) ->
                    Column(
                        Modifier.weight(1f).background(MaterialTheme.colorScheme.surface, RoundedCornerShape(12.dp)).padding(horizontal = 7.dp, vertical = 9.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(3.dp)
                    ) {
                        Text(code, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
                        Text(String.format(Locale.CHINA, if (unit == "kg") "%.2f" else "%.1f", value) + " $unit", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold, maxLines = 1)
                        Text(description, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
                    }
                }
            }
            Text(
                "中间位置两侧的范围，覆盖参考人群中间约一半的测量值。中间值不是目标值，也不是及格线。",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurface
            )
            Text(
                "本次测量 ${String.format(Locale.CHINA, if (unit == "kg") "%.2f" else "%.1f", measuredValue)} $unit，${differenceLabel} P50 ${String.format(Locale.CHINA, if (unit == "kg") "%.2f" else "%.1f", kotlin.math.abs(difference))} $unit",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.primary,
                fontWeight = FontWeight.SemiBold
            )
            TextButton(onClick = onToggleExpanded, modifier = Modifier.align(Alignment.End)) {
                Text(if (expanded) "收起其他参考值" else "查看更宽的参考范围")
            }
            if (expanded) {
                Text(
                    listOf(
                        "P3 ${String.format(Locale.CHINA, if (unit == "kg") "%.2f" else "%.1f", reference.p3)}",
                        "P10 ${String.format(Locale.CHINA, if (unit == "kg") "%.2f" else "%.1f", reference.p10)}",
                        "P90 ${String.format(Locale.CHINA, if (unit == "kg") "%.2f" else "%.1f", reference.p90)}",
                        "P97 ${String.format(Locale.CHINA, if (unit == "kg") "%.2f" else "%.1f", reference.p97)}"
                    ).joinToString("   ·   ") { "$it $unit" },
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Text(
                    "这些是分布两端的参考位置，用于帮助理解曲线范围；单次百分位不能单独判断宝宝是否健康。",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}
