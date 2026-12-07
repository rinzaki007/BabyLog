package com.rinzaki.babylog

import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import com.rinzaki.babylog.data.BabyEntity
import com.rinzaki.babylog.data.BabyEventEntity
import com.rinzaki.babylog.data.BabyLogDao
import com.rinzaki.babylog.data.BabyPhotoEntity
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.flowOf
import java.time.LocalDate
import java.time.ZoneId

/**
 * Owns the app-wide Room observation boundary.
 *
 * Feature pages receive stable snapshots from this state instead of each
 * rebuilding their own database observation flows inside the app shell.
 * Persistence, schema, and sync behavior remain in their existing owners.
 */
internal data class BabyLogObservedData(
    val baby: BabyEntity?,
    val todayEvents: List<BabyEventEntity>,
    val growthEvents: List<BabyEventEntity>,
    val milestoneEvents: List<BabyEventEntity>,
    val solidFoodEvents: List<BabyEventEntity>,
    val vaccineEvents: List<BabyEventEntity>,
    val eventRevision: String,
    val allEvents: List<BabyEventEntity>,
    val feedingIntervalNow: Long,
    val photos: List<BabyPhotoEntity>,
    val photoCount: Int,
    val photoRevision: String
)

@Composable
internal fun rememberBabyLogObservedData(
    dao: BabyLogDao,
    todayDate: LocalDate
): BabyLogObservedData {
    val babies by dao.observeBabies().collectAsState(initial = emptyList())
    val baby = babies.firstOrNull()
    val todayStartAt = remember(baby?.id, todayDate) {
        todayDate.atStartOfDay(ZoneId.systemDefault()).toInstant().toEpochMilli()
    }
    val todayEndAt = remember(baby?.id, todayDate) {
        todayDate.plusDays(1).atStartOfDay(ZoneId.systemDefault()).toInstant().toEpochMilli()
    }
    val todayEventsFlow = remember(baby?.id, todayStartAt, todayEndAt) {
        if (baby == null) flowOf(emptyList())
        else dao.observeNonVaccineEventsInRange(baby.id, todayStartAt, todayEndAt)
    }
    val todayEvents by todayEventsFlow.collectAsState(initial = emptyList())

    val growthEventsFlow = remember(baby?.id) {
        if (baby == null) flowOf(emptyList()) else dao.observeEventsByType(baby.id, "GROWTH")
    }
    val growthEvents by growthEventsFlow.collectAsState(initial = emptyList())

    val milestoneEventsFlow = remember(baby?.id) {
        if (baby == null) flowOf(emptyList()) else dao.observeEventsByType(baby.id, "MILESTONE")
    }
    val milestoneEvents by milestoneEventsFlow.collectAsState(initial = emptyList())

    val solidFoodEventsFlow = remember(baby?.id) {
        if (baby == null) flowOf(emptyList()) else dao.observeEventsByType(baby.id, "SOLID_FOOD")
    }
    val solidFoodEvents by solidFoodEventsFlow.collectAsState(initial = emptyList())

    val vaccineEventsFlow = remember(baby?.id) {
        if (baby == null) flowOf(emptyList()) else dao.observeEventsByType(baby.id, "VACCINE")
    }
    val vaccineEvents by vaccineEventsFlow.collectAsState(initial = emptyList())

    val eventRevisionFlow = remember(baby?.id) {
        if (baby == null) flowOf("0:0") else dao.observeEventRevision(baby.id)
    }
    val eventRevision by eventRevisionFlow.collectAsState(initial = "0:0")

    val allEventsFlow = remember(baby?.id) {
        if (baby == null) flowOf(emptyList()) else dao.observeEvents(baby.id)
    }
    val allEvents by allEventsFlow.collectAsState(initial = emptyList())

    val feedingIntervalNow by produceState(initialValue = System.currentTimeMillis()) {
        while (true) {
            val untilNextMinute = 60_000L - (System.currentTimeMillis() % 60_000L)
            delay(untilNextMinute)
            value = System.currentTimeMillis()
        }
    }

    val photosFlow = remember(baby?.id) {
        if (baby == null) flowOf(emptyList()) else dao.observePhotoPage(baby.id, 60, 0)
    }
    val photos by photosFlow.collectAsState(initial = emptyList())

    val photoCountFlow = remember(baby?.id) {
        if (baby == null) flowOf(0) else dao.observePhotoCount(baby.id)
    }
    val photoCount by photoCountFlow.collectAsState(initial = 0)

    val photoRevisionFlow = remember(baby?.id) {
        if (baby == null) flowOf("0:0") else dao.observePhotoRevision(baby.id)
    }
    val photoRevision by photoRevisionFlow.collectAsState(initial = "0:0")

    return BabyLogObservedData(
        baby = baby,
        todayEvents = todayEvents,
        growthEvents = growthEvents,
        milestoneEvents = milestoneEvents,
        solidFoodEvents = solidFoodEvents,
        vaccineEvents = vaccineEvents,
        eventRevision = eventRevision,
        allEvents = allEvents,
        feedingIntervalNow = feedingIntervalNow,
        photos = photos,
        photoCount = photoCount,
        photoRevision = photoRevision
    )
}
