package com.rinziaki.babylog

import androidx.compose.ui.unit.dp

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import com.rinziaki.babylog.data.BabyEventEntity
import com.rinziaki.babylog.data.BabyPhotoEntity
import java.time.LocalDate

/**
 * A single event row in the daily timeline, including its day heading and
 * associated photo strips. Navigation and record actions stay with the screen.
 */
@Composable
internal fun TimelineEventItem(
    event: BabyEventEntity,
    eventDay: LocalDate,
    showDayHeader: Boolean,
    dayCount: Int,
    linkedPhotos: List<BabyPhotoEntity>,
    dayPhotos: List<BabyPhotoEntity>,
    showDayPhotos: Boolean,
    onEventClick: () -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
    onPhotoClick: (BabyPhotoEntity) -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
        if (showDayHeader) TimelineDayHeader(eventDay, dayCount)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
            EventCard(
                event,
                modifier = Modifier.fillMaxWidth(),
                onClick = onEventClick,
                onEdit = onEdit,
                onDelete = onDelete
            )
        }
        if (linkedPhotos.isNotEmpty()) {
            TimelinePhotoStrip(linkedPhotos, title = "关联照片", onPhotoClick = onPhotoClick)
        }
        if (showDayPhotos && dayPhotos.isNotEmpty()) {
            TimelinePhotoStrip(dayPhotos, onPhotoClick = onPhotoClick)
        }
    }
}
