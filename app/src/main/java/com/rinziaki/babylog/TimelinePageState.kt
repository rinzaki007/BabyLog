package com.rinziaki.babylog

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.rinziaki.babylog.data.BabyEventEntity
import com.rinziaki.babylog.data.BabyLogDao
import com.rinziaki.babylog.data.BabyPhotoEntity
import kotlinx.coroutines.CancellationException
import java.time.Instant
import java.time.ZoneId

/**
 * Owns timeline query results, linked-photo loading, pagination, and recoverable
 * loading state. Filter selection remains with the app shell because it also
 * coordinates home shortcuts and navigation into the timeline.
 */
internal class TimelinePageState {
    var events by mutableStateOf<List<BabyEventEntity>>(emptyList())
        private set
    var photos by mutableStateOf<List<BabyPhotoEntity>>(emptyList())
        private set
    var linkedPhotos by mutableStateOf<Map<String, List<BabyPhotoEntity>>>(emptyMap())
        private set
    var total by mutableStateOf(0)
        private set
    var loading by mutableStateOf(true)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var loadMoreError by mutableStateOf<String?>(null)
        private set
    private var retryToken by mutableStateOf(0)

    fun retry() {
        retryToken++
    }

    internal suspend fun loadFirstPage(
        dao: BabyLogDao,
        babyId: String?,
        startAt: Long?,
        endAt: Long?,
        eventType: String?
    ) {
        error = null
        loadMoreError = null
        if (babyId == null) {
            events = emptyList()
            total = 0
            loading = false
            return
        }
        loading = true
        try {
            events = dao.getTimelinePage(babyId, startAt, endAt, eventType, 100, 0)
            total = dao.countTimelineEvents(babyId, startAt, endAt, eventType)
        } catch (exception: CancellationException) {
            throw exception
        } catch (exception: Exception) {
            events = emptyList()
            total = 0
            error = exception.message?.takeIf { it.isNotBlank() } ?: "加载记录失败，请重试"
        } finally {
            loading = false
        }
    }

    internal suspend fun loadLinkedPhotos(
        dao: BabyLogDao,
        babyId: String?,
        photoRevision: String
    ) {
        if (babyId == null || events.isEmpty()) {
            photos = emptyList()
            linkedPhotos = emptyMap()
            return
        }
        val zone = ZoneId.systemDefault()
        val days = events.map { Instant.ofEpochMilli(it.occurredAt).atZone(zone).toLocalDate() }
        val startAt = days.minOrNull()!!.atStartOfDay(zone).toInstant().toEpochMilli()
        val endAt = days.maxOrNull()!!.plusDays(1).atStartOfDay(zone).toInstant().toEpochMilli()
        photos = dao.getPhotosInRange(babyId, startAt, endAt, 300)
        val linkedByEvent = linkedMapOf<String, List<BabyPhotoEntity>>()
        events.forEach { event ->
            val linked = PhotoEventAssociation.photoIds(event).mapNotNull { photoId ->
                dao.getPhoto(photoId)?.takeIf { it.babyId == babyId && it.deletedAt == null }
            }.distinctBy { it.id }
            if (linked.isNotEmpty()) linkedByEvent[event.id] = linked
        }
        linkedPhotos = linkedByEvent
    }

    internal suspend fun loadMore(
        dao: BabyLogDao,
        babyId: String?,
        startAt: Long?,
        endAt: Long?,
        eventType: String?
    ) {
        if (babyId == null || events.isEmpty()) return
        loading = true
        loadMoreError = null
        try {
            val cursor = events.last()
            val nextPage = dao.getTimelinePageAfter(
                babyId, startAt, endAt, eventType, cursor.occurredAt, cursor.id, 100
            )
            val existingIds = events.mapTo(mutableSetOf()) { it.id }
            events = events + nextPage.filterNot { it.id in existingIds }
        } catch (exception: CancellationException) {
            throw exception
        } catch (exception: Exception) {
            loadMoreError = exception.message?.takeIf { it.isNotBlank() } ?: "加载更多记录失败，请重试"
        } finally {
            loading = false
        }
    }
}

@Composable
internal fun rememberTimelinePageState(
    dao: BabyLogDao,
    babyId: String?,
    eventType: String?,
    startAt: Long?,
    endAt: Long?,
    eventRevision: String,
    photoRevision: String
): TimelinePageState {
    val state = remember { TimelinePageState() }
    LaunchedEffect(babyId, eventType, startAt, endAt, eventRevision, state, state.retryToken) {
        state.loadFirstPage(dao, babyId, startAt, endAt, eventType)
    }
    LaunchedEffect(babyId, state.events, photoRevision, state) {
        state.loadLinkedPhotos(dao, babyId, photoRevision)
    }
    return state
}
