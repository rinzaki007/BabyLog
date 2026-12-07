package com.rinzaki.babylog

import android.widget.Toast
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import com.rinzaki.babylog.data.BabyEntity
import com.rinzaki.babylog.data.BabyEventEntity
import com.rinzaki.babylog.data.BabyLogDao
import com.rinzaki.babylog.data.SyncOperationEntity
import com.rinzaki.babylog.sync.SyncPreferences
import com.rinzaki.babylog.sync.SyncScheduler
import com.rinzaki.babylog.sync.eventSyncPayload
import kotlinx.coroutines.launch
import java.util.UUID

/** Owns the record creation/editing flow and its local-first persistence boundary. */
internal class RecordEditorState {
    var addingEvent by mutableStateOf<String?>(null)
    var showRecordTypePicker by mutableStateOf(false)
    var editingEvent by mutableStateOf<BabyEventEntity?>(null)
    var savingEvent by mutableStateOf(false)
}

@Composable
internal fun rememberRecordEditorState(): RecordEditorState = remember { RecordEditorState() }

@Composable
internal fun RecordEditorHost(
    dao: BabyLogDao,
    baby: BabyEntity?,
    state: RecordEditorState
) {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()

    if (state.showRecordTypePicker) {
        RecordTypePickerSheet(
            onDismiss = { state.showRecordTypePicker = false },
            onSelect = { type ->
                state.showRecordTypePicker = false
                state.addingEvent = type
            }
        )
    }

    val currentEvent = state.editingEvent
    if ((state.addingEvent != null || currentEvent != null) && baby != null) {
        EventEditor(
            eventType = currentEvent?.eventType ?: state.addingEvent!!,
            existing = currentEvent,
            onDismiss = {
                if (!state.savingEvent) {
                    state.addingEvent = null
                    state.editingEvent = null
                }
            },
            saving = state.savingEvent
        ) { type, payload, occurredAt, keepOpen, onComplete ->
            if (state.savingEvent) return@EventEditor
            state.savingEvent = true
            val now = System.currentTimeMillis()
            scope.launch {
                try {
                    val event = currentEvent?.copy(
                        eventType = type,
                        occurredAt = occurredAt,
                        payloadJson = payload.toString(),
                        updatedAt = now,
                        syncStatus = "PENDING",
                        deletedAt = null
                    ) ?: BabyEventEntity(
                        UUID.randomUUID().toString(),
                        baby.id,
                        type,
                        occurredAt,
                        payload.toString(),
                        null,
                        now
                    )
                    dao.upsertEvent(event)
                    if (SyncPreferences.familyId(context).isNotBlank()) {
                        try {
                            dao.clearPendingOperations("event", event.id)
                            dao.enqueueOperation(
                                SyncOperationEntity(
                                    UUID.randomUUID().toString(),
                                    "event",
                                    event.id,
                                    "upsert",
                                    eventSyncPayload(event).toString(),
                                    event.serverVersion,
                                    now
                                )
                            )
                            SyncScheduler.enqueue(context)
                        } catch (syncError: Exception) {
                            Toast.makeText(
                                context,
                                "记录已保存到本机，但同步任务创建失败，请稍后重试",
                                Toast.LENGTH_LONG
                            ).show()
                        }
                    }
                    onComplete(true)
                    if (!keepOpen) {
                        state.addingEvent = null
                        state.editingEvent = null
                    }
                } catch (error: Exception) {
                    onComplete(false)
                    Toast.makeText(
                        context,
                        "保存记录失败，请检查后重试",
                        Toast.LENGTH_LONG
                    ).show()
                } finally {
                    state.savingEvent = false
                }
            }
        }
    }
}
