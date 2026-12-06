package com.rinzaki.babylog

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.unit.dp
import androidx.compose.ui.text.font.FontWeight
import java.util.Locale

@Composable
internal fun GrowthMonthlyReviewCard(allPoints: List<Pair<Long, Float>>, unit: String) {
    Card(shape = RoundedCornerShape(22.dp)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            val longTerm = remember(allPoints) { growthMonthlySummaries(allPoints) }
            val interval = remember(allPoints) { growthMeasurementInterval(allPoints) }
            var showAllMonths by remember(allPoints) { mutableStateOf(false) }
            Spacer(Modifier.height(4.dp))
            Text("按月回顾", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
            Text("只汇总当月真实记录；没有测量的月份会自动跳过，不会估算数值。", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (interval == null) {
                Text(
                    if (allPoints.isEmpty()) {
                        "还没有该项成长测量记录，添加体重、身长或头围数据后会在这里显示变化。"
                    } else {
                        "目前只有一次有效测量；至少记录两次，才能计算两次测量之间的变化。"
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            interval?.let { observed ->
                val sign = if (observed.change > 0f) "+" else ""
                val rate = observed.changePer30Days?.let { value ->
                    val rateSign = if (value > 0f) "+" else ""
                    " · 约 $rateSign${"%.2f".format(Locale.CHINA, value)} $unit/30天"
                } ?: ""
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.38f)
                ) {
                    Text(
                        "最近两次：间隔 ${observed.elapsedDays} 天，变化 $sign${"%.2f".format(Locale.CHINA, observed.change)} $unit$rate",
                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurface
                    )
                }
            }
            if (longTerm.isEmpty()) {
                Text("累计测量后，这里会显示每月变化。", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            } else {
                val newestFirst = longTerm.asReversed()
                val visibleMonths = if (showAllMonths) newestFirst else newestFirst.take(3)
                visibleMonths.forEach { month ->
                    val changeSign = if (month.change > 0f) "+" else ""
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.38f)
                    ) {
                        Column(
                            Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                            verticalArrangement = Arrangement.spacedBy(7.dp)
                        ) {
                            Row(
                                Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                    Text("${month.month.year}年${month.month.monthValue}月", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                                    Text("本月记录 ${month.measurementCount} 次", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                Text("${"%.2f".format(Locale.CHINA, month.latestValue)} $unit", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                            }
                            Text(
                                if (month.measurementCount > 1) {
                                    "本月从 ${"%.2f".format(Locale.CHINA, month.firstValue)} 到 ${"%.2f".format(Locale.CHINA, month.latestValue)} $unit，变化 $changeSign${"%.2f".format(Locale.CHINA, month.change)} $unit（相隔 ${month.spanDays} 天）"
                                } else {
                                    month.previousValue?.let { previous ->
                                        val previousSign = if (month.latestValue > previous) "+" else ""
                                        val gap = month.daysSincePreviousMeasurement?.let { "，相隔 ${it} 天" } ?: ""
                                        "较上一次测量 $previousSign${"%.2f".format(Locale.CHINA, month.latestValue - previous)} $unit$gap"
                                    } ?: "这个月只有一次记录，暂时无法计算变化"
                                },
                                modifier = Modifier.fillMaxWidth(),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }
                if (longTerm.size > 3) {
                    TextButton(
                        onClick = { showAllMonths = !showAllMonths },
                        modifier = Modifier.align(Alignment.CenterHorizontally)
                    ) {
                        Text(if (showAllMonths) "收起" else "查看全部 · ${longTerm.size} 个月")
                    }
                }
            }
            Text("这里只比较真实测量记录，不预测之后会长多少，也不作医学判断。", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
