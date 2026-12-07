package com.rinzaki.babylog

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.rinzaki.babylog.data.BabyLogDao
import com.rinzaki.babylog.sync.SyncPreferences
import com.rinzaki.babylog.sync.SyncScheduler
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/**
 * Owns the foreground observation and scheduling loop for optional family sync.
 *
 * Local records remain authoritative and available offline. This state only
 * reflects the existing sync preferences and queue; it does not enable sync
 * or change persistence, retry, or conflict-resolution behavior.
 */
internal data class FamilySyncState(
    val lastSyncAt: Long,
    val syncError: String?,
    val syncing: Boolean,
    val syncConsistency: String?,
    val pendingSyncCount: Int,
    val syncConflictCount: Int
)

@Composable
internal fun rememberFamilySyncState(
    dao: BabyLogDao,
    appContext: Context
): FamilySyncState {
    var lastSyncAt by remember { mutableStateOf(SyncPreferences.lastSyncAt(appContext)) }
    var syncError by remember { mutableStateOf(SyncPreferences.lastSyncError(appContext)) }
    var syncing by remember { mutableStateOf(SyncPreferences.isSyncing(appContext)) }
    var syncConsistency by remember { mutableStateOf(SyncPreferences.lastConsistency(appContext)) }
    var pendingSyncCount by remember { mutableStateOf(0) }
    var syncConflictCount by remember { mutableStateOf(0) }

    LaunchedEffect(dao, appContext) {
        if (SyncPreferences.familyId(appContext).isNotBlank()) {
            SyncScheduler.schedule(appContext)
        }
        var lastForegroundSync = 0L
        while (true) {
            lastSyncAt = SyncPreferences.lastSyncAt(appContext)
            syncError = SyncPreferences.lastSyncError(appContext)
            syncing = SyncPreferences.isSyncing(appContext)
            syncConsistency = SyncPreferences.lastConsistency(appContext)
            val queueCounts = withContext(Dispatchers.IO) {
                dao.pendingOperationCount() to dao.conflictOperationCount()
            }
            pendingSyncCount = queueCounts.first
            syncConflictCount = queueCounts.second

            val now = System.currentTimeMillis()
            if (SyncPreferences.familyId(appContext).isNotBlank() &&
                now - lastForegroundSync >= 30_000L
            ) {
                SyncScheduler.enqueue(appContext)
                lastForegroundSync = now
            }
            delay(5_000L)
        }
    }

    return FamilySyncState(
        lastSyncAt = lastSyncAt,
        syncError = syncError,
        syncing = syncing,
        syncConsistency = syncConsistency,
        pendingSyncCount = pendingSyncCount,
        syncConflictCount = syncConflictCount
    )
}
