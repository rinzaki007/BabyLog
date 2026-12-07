package com.rinzaki.babylog

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.data.BabyEventEntity
import com.rinzaki.babylog.data.BabyPhotoEntity
import com.rinzaki.babylog.ui.theme.BabyLogThemeStyle
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/**
 * Timeline page presentation and interaction wiring.
 *
 * Data loading and persistence remain in the app state owner; this feature
 * scope owns the timeline's visual structure, filters, empty/error states,
 * event rows, and pagination affordances.
 */
internal fun LazyListScope.timelinePageContent(
    events: List<BabyEventEntity>,
    totalCount: Int,
    loading: Boolean,
    error: String?,
    loadMoreError: String?,
    selectedStartDate: LocalDate?,
    selectedEndDate: LocalDate?,
    selectedEventFilter: String,
    selectedTheme: BabyLogThemeStyle,
    dayCounts: Map<LocalDate, Int>,
    linkedPhotos: Map<String, List<BabyPhotoEntity>>,
    photosByDay: Map<LocalDate, List<BabyPhotoEntity>>,
    lastEventIdByDay: Map<LocalDate, String>,
    onAddRecord: () -> Unit,
    onStartDateClick: () -> Unit,
    onEndDateClick: () -> Unit,
    onDatePresetClick: (String) -> Unit,
    onCategoryClick: (String) -> Unit,
    onResetFilters: () -> Unit,
    onRetry: () -> Unit,
    onLoadMore: () -> Unit,
    onEventClick: (BabyEventEntity) -> Unit,
    onEdit: (BabyEventEntity) -> Unit,
    onDelete: (BabyEventEntity) -> Unit,
    onPhotoClick: (BabyPhotoEntity) -> Unit
) {
    item {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(2.dp)
            ) {
                Text("记录列表", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Text(
                    "共 ${totalCount} 条记录",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            FilledTonalButton(onClick = onAddRecord) {
                Text("＋ 记一笔")
            }
        }
    }
    item {
        TimelineFilterControls(
            selectedStartDate = selectedStartDate,
            selectedEndDate = selectedEndDate,
            selectedEventFilter = selectedEventFilter,
            isDatePresetSelected = { preset ->
                timelineDatePresetIsSelected(preset, LocalDate.now(), selectedStartDate, selectedEndDate)
            },
            onStartDateClick = onStartDateClick,
            onEndDateClick = onEndDateClick,
            onDatePresetClick = onDatePresetClick,
            onCategoryClick = onCategoryClick,
            onResetClick = onResetFilters
        )
    }
    if (events.isEmpty() && loading && error == null) {
        item { TimelineLoadingState() }
    }
    if (error != null) {
        item {
            TimelineErrorState(
                message = error,
                isLoading = loading,
                onRetry = onRetry
            )
        }
    }
    if (events.isEmpty() && !loading && error == null) {
        item {
            val emptyState = timelineEmptyState(
                hasDateFilter = selectedStartDate != null || selectedEndDate != null,
                selectedFilter = selectedEventFilter
            )
            TimelineEmptyStateContent(
                theme = selectedTheme,
                title = emptyState.title,
                description = emptyState.description,
                onClearFilters = if (emptyState.canClearFilters) onResetFilters else null
            )
        }
    } else {
        itemsIndexed(events, key = { _, event -> event.id }) { index, event ->
            val zone = ZoneId.systemDefault()
            val eventDay = Instant.ofEpochMilli(event.occurredAt).atZone(zone).toLocalDate()
            val previousDay = events.getOrNull(index - 1)
                ?.let { Instant.ofEpochMilli(it.occurredAt).atZone(zone).toLocalDate() }
            TimelineEventItem(
                event = event,
                eventDay = eventDay,
                showDayHeader = index == 0 || previousDay != eventDay,
                dayCount = dayCounts[eventDay] ?: 1,
                linkedPhotos = linkedPhotos[event.id].orEmpty(),
                dayPhotos = photosByDay[eventDay].orEmpty(),
                showDayPhotos = lastEventIdByDay[eventDay] == event.id,
                onEventClick = { onEventClick(event) },
                onEdit = { onEdit(event) },
                onDelete = { onDelete(event) },
                onPhotoClick = onPhotoClick
            )
        }
    }
    if (loadMoreError != null) {
        item {
            TimelineLoadMoreError(
                message = loadMoreError,
                isLoading = loading,
                onRetry = onLoadMore
            )
        }
    }
    if (events.size < totalCount) {
        item {
            TimelineLoadMoreButton(
                isLoading = loading,
                displayedCount = events.size,
                totalCount = totalCount,
                onClick = onLoadMore
            )
        }
    }
    if (events.isNotEmpty() && events.size >= totalCount && loadMoreError == null) {
        item { TimelineEndOfListLabel(count = events.size) }
    }
}
