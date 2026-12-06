package com.rinzaki.babylog

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.ui.unit.dp
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import java.util.Locale

@Composable
internal fun GrowthCurveControls(
    latestValue: Float?,
    delta: Float?,
    unit: String,
    metric: String,
    range: String,
    onMetricChange: (String) -> Unit,
    onRangeChange: (String) -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("成长曲线", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Text("每个点都是一次真实测量；背景范围是同月龄参考值", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(latestValue?.let { "${"%.2f".format(Locale.CHINA, it)} $unit" } ?: "暂无数据", color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleMedium)
                if (delta != null) {
                    val sign = if (delta > 0) "+" else ""
                    Text("较上次 $sign${"%.2f".format(Locale.CHINA, delta)} $unit", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        SelectionRow(listOf("体重", "身长", "头围"), metric, onMetricChange)
        SelectionRow(listOf("近 30 天", "近 90 天", "近半年", "近一年", "全部"), range, onRangeChange)
    }
}
