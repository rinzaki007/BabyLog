package com.rinzaki.babylog

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.FilterChip
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * Date-range and event-category controls for the daily record timeline.
 *
 * State and date-range decisions remain owned by the screen; this component
 * only renders the controls and forwards user actions.
 */
@Composable
internal fun TimelineFilterControls(
    selectedStartDate: LocalDate?,
    selectedEndDate: LocalDate?,
    selectedEventFilter: String,
    isDatePresetSelected: (String) -> Boolean,
    onStartDateClick: () -> Unit,
    onEndDateClick: () -> Unit,
    onDatePresetClick: (String) -> Unit,
    onCategoryClick: (String) -> Unit,
    onResetClick: () -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        androidx.compose.foundation.layout.Row(
            horizontalArrangement = Arrangement.spacedBy(7.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            OutlinedButton(
                onClick = onStartDateClick,
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 7.dp)
            ) {
                Text(
                    selectedStartDate?.format(DateTimeFormatter.ofPattern("M月d日", Locale.CHINA))?.let { "从 $it" } ?: "开始日期",
                    maxLines = 1
                )
            }
            OutlinedButton(
                onClick = onEndDateClick,
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 7.dp)
            ) {
                Text(
                    selectedEndDate?.format(DateTimeFormatter.ofPattern("M月d日", Locale.CHINA))?.let { "至 $it" } ?: "结束日期",
                    maxLines = 1
                )
            }
            if (selectedStartDate != null || selectedEndDate != null || selectedEventFilter != "全部") {
                TextButton(
                    onClick = onResetClick,
                    contentPadding = PaddingValues(horizontal = 4.dp, vertical = 7.dp)
                ) { Text("重置") }
            }
        }
        LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            items(listOf("今天", "昨天", "本周", "本月", "近7天", "近30天", "近90天", "全部日期")) { preset ->
                FilterChip(
                    selected = isDatePresetSelected(preset),
                    onClick = { onDatePresetClick(preset) },
                    label = { Text(preset) }
                )
            }
        }
        LazyRow(horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            items(listOf("全部", "喂养", "辅食记录", "补充记录", "大小便", "睡眠", "体温记录", "成长测量", "成长里程碑", "成长足迹", "其他")) { category ->
                FilterChip(
                    selected = selectedEventFilter == category,
                    onClick = { onCategoryClick(category) },
                    label = { Text(category) }
                )
            }
        }
    }
}
