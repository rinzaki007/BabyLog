package com.rinzaki.babylog

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.data.BabyEntity
import com.rinzaki.babylog.data.BabyEventEntity
import java.text.SimpleDateFormat
import java.time.ZoneId
import java.util.Date
import java.util.Locale

@Composable
private fun GrowthOverviewSparkline(values: List<Float>) {
    val lineColor = MaterialTheme.colorScheme.primary
    val pointColor = MaterialTheme.colorScheme.secondary
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(2.dp)
    ) {
        Canvas(Modifier.width(56.dp).height(30.dp)) {
            if (values.isNotEmpty()) {
                val left = 3.dp.toPx()
                val right = size.width - left
                val top = 4.dp.toPx()
                val bottom = size.height - top
                val minimum = values.minOrNull() ?: 0f
                val maximum = values.maxOrNull() ?: minimum
                val span = (maximum - minimum).takeIf { it.isFinite() && it > 0f } ?: 1f
                val coordinates = values.mapIndexed { index, value ->
                    val x = if (values.size == 1) size.width / 2f
                    else left + (right - left) * index / (values.size - 1).toFloat()
                    val y = if (maximum == minimum) size.height / 2f
                    else bottom - ((value - minimum) / span) * (bottom - top)
                    Offset(x, y)
                }
                coordinates.zipWithNext().forEach { (start, end) ->
                    drawLine(
                        color = lineColor,
                        start = start,
                        end = end,
                        strokeWidth = 2.dp.toPx(),
                        cap = androidx.compose.ui.graphics.StrokeCap.Round
                    )
                }
                coordinates.forEach { point ->
                    drawCircle(
                        color = pointColor,
                        radius = 2.5.dp.toPx(),
                        center = point
                    )
                }
            }
        }
        Text(
            if (values.isEmpty()) "暂无走势" else "最近走势",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
internal fun GrowthOverviewCard(baby: BabyEntity, events: List<BabyEventEntity>) {
    val zone = remember { ZoneId.systemDefault() }
    val asOf = remember { System.currentTimeMillis() }
    val metrics = remember(baby, events, zone, asOf) {
        listOf(
            Triple("体重", "kg", growthMetricOverview(baby, events, "weightGrams", asOf, zone)),
            Triple("身长 / 身高", "cm", growthMetricOverview(baby, events, "lengthCm", asOf, zone)),
            Triple("头围", "cm", growthMetricOverview(baby, events, "headCircumferenceCm", asOf, zone))
        )
    }
    val referenceHints = metrics.mapNotNull { it.third.referenceHint }.distinct()

    Card(shape = RoundedCornerShape(22.dp)) {
        Column(
            Modifier.fillMaxWidth().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("成长总览", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Text(
                    "汇总三项指标最近一次实际测量及变化",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            metrics.forEachIndexed { index, (label, unit, overview) ->
                Column(
                    Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(label, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                        Text(
                            overview.value?.let { value ->
                                String.format(Locale.CHINA, if (unit == "kg") "%.2f %s" else "%.1f %s", value, unit)
                            } ?: "暂无数据",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.primary
                        )
                    }
                    Row(
                        Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            overview.measuredAt?.let { measuredAt ->
                                Text(
                                    SimpleDateFormat("M月d日", Locale.CHINA).format(Date(measuredAt)) +
                                        " · " + growthMeasurementAgeLabel(baby.birthTime, measuredAt, zone),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            } ?: Text(
                                "尚无测量记录",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            if (overview.comparison != null) {
                                val comparison = overview.comparison
                                val sign = if (comparison.change > 0f) "+" else ""
                                Text(
                                    "较上次 $sign${String.format(Locale.CHINA, "%.2f", comparison.change)} $unit · 间隔 ${comparison.elapsedDays} 天",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            } else if (overview.value != null) {
                                Text(
                                    "首次记录 · 后续测量后显示变化",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            overview.percentileBand?.let { band ->
                                Text(
                                    "中国标准参考：${readableGrowthPosition(band)}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.primary
                                )
                            }
                        }
                        if (overview.recentValues.isNotEmpty()) GrowthOverviewSparkline(overview.recentValues)
                    }
                }
                if (index != metrics.lastIndex) {
                    Spacer(
                        Modifier.fillMaxWidth().height(1.dp)
                            .background(MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.55f))
                    )
                }
            }
            referenceHints.forEach { hint ->
                Text(
                    hint,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            Text(
                "百分位仅用于同月龄同性别参考对照，不代表健康诊断。",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

