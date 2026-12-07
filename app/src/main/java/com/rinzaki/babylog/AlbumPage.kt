package com.rinzaki.babylog

import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.platform.LocalContext
import com.rinzaki.babylog.data.BabyEntity
import com.rinzaki.babylog.data.BabyEventEntity
import com.rinzaki.babylog.data.BabyLogDao
import com.rinzaki.babylog.data.BabyPhotoEntity
import com.rinzaki.babylog.data.SyncOperationEntity
import com.rinzaki.babylog.sync.SyncPreferences
import com.rinzaki.babylog.sync.SyncScheduler
import com.rinzaki.babylog.sync.deletePhotoLocalArtifacts
import com.rinzaki.babylog.sync.eventSyncPayload
import com.rinzaki.babylog.sync.mimeTypeForPath
import com.rinzaki.babylog.sync.photoSyncPayload
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID

/**
 * Owns the album page's local file and sync-queue orchestration.
 *
 * The app shell supplies observed data and the selected timeline photo; album
 * mutations stay with the album feature instead of expanding MainActivity.
 * Local photo files remain authoritative and NAS sync remains opt-in.
 */
@Composable
internal fun BabyAlbumPage(
    dao: BabyLogDao,
    baby: BabyEntity,
    photos: List<BabyPhotoEntity>,
    photoCount: Int,
    allEvents: List<BabyEventEntity>,
    initialPhoto: BabyPhotoEntity?,
    onInitialPhotoConsumed: () -> Unit
) {
    val appContext = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()

    BabyAlbumSection(
        baby = baby,
        photos = photos,
        photoCount = photoCount,
        onLoadMore = { beforeTakenAt, beforeId, limit ->
            dao.getPhotoPageAfter(baby.id, beforeTakenAt, beforeId, limit)
        },
        onAdd = { uri, takenAt ->
            scope.launch {
                runCatching {
                    val mime = appContext.contentResolver.getType(uri) ?: "image/jpeg"
                    require(mime in setOf("image/jpeg", "image/png", "image/webp", "image/heic", "image/heif")) {
                        "暂不支持该照片格式：$mime"
                    }
                    val extension = when (mime) {
                        "image/png" -> ".png"
                        "image/webp" -> ".webp"
                        "image/heic" -> ".heic"
                        "image/heif" -> ".heif"
                        else -> ".jpg"
                    }
                    val folder = File(appContext.filesDir, "baby_album").apply { mkdirs() }
                    val photoId = UUID.randomUUID().toString()
                    val destination = File(folder, photoId + extension)
                    withContext(Dispatchers.IO) {
                        appContext.contentResolver.openInputStream(uri)?.use { input ->
                            destination.outputStream().use { output -> input.copyTo(output) }
                        } ?: error("无法读取所选照片")
                    }
                    val now = System.currentTimeMillis()
                    val photo = BabyPhotoEntity(photoId, baby.id, destination.absolutePath, null, takenAt, now, now)
                    dao.upsertPhoto(photo)
                    if (SyncPreferences.familyId(appContext).isNotBlank()) {
                        dao.enqueueOperation(
                            SyncOperationEntity(
                                UUID.randomUUID().toString(),
                                "photo",
                                photo.id,
                                "upsert",
                                photoSyncPayload(photo, mime).toString(),
                                photo.serverVersion,
                                now
                            )
                        )
                        SyncScheduler.enqueue(appContext)
                    }
                }
            }
        },
        initialPhoto = initialPhoto,
        onInitialPhotoConsumed = onInitialPhotoConsumed,
        onCaption = { photo, caption ->
            scope.launch {
                val updated = photo.copy(
                    caption = caption,
                    updatedAt = System.currentTimeMillis(),
                    syncStatus = "PENDING"
                )
                dao.upsertPhoto(updated)
                if (SyncPreferences.familyId(appContext).isNotBlank()) {
                    dao.clearPendingOperations("photo", photo.id)
                    dao.enqueueOperation(
                        SyncOperationEntity(
                            UUID.randomUUID().toString(),
                            "photo",
                            photo.id,
                            "upsert",
                            photoSyncPayload(updated, mimeTypeForPath(updated.localPath)).toString(),
                            photo.serverVersion,
                            updated.updatedAt
                        )
                    )
                    SyncScheduler.enqueue(appContext)
                }
            }
        },
        onDelete = { photo ->
            scope.launch {
                val now = System.currentTimeMillis()
                allEvents.filter { photo.id in PhotoEventAssociation.photoIds(it) }.forEach { event ->
                    val updated = PhotoEventAssociation.withPhotoLink(event, photo.id, false)
                        .copy(updatedAt = now, syncStatus = "PENDING")
                    dao.upsertEvent(updated)
                    if (SyncPreferences.familyId(appContext).isNotBlank()) {
                        dao.clearPendingOperations("event", updated.id)
                        dao.enqueueOperation(
                            SyncOperationEntity(
                                UUID.randomUUID().toString(),
                                "event",
                                updated.id,
                                "upsert",
                                eventSyncPayload(updated).toString(),
                                updated.serverVersion,
                                now
                            )
                        )
                    }
                }
                dao.softDeletePhoto(photo.id, now)
                if (SyncPreferences.familyId(appContext).isNotBlank()) {
                    dao.clearPendingOperations("photo", photo.id)
                    dao.enqueueOperation(
                        SyncOperationEntity(
                            UUID.randomUUID().toString(),
                            "photo",
                            photo.id,
                            "delete",
                            photoSyncPayload(photo, mimeTypeForPath(photo.localPath)).toString(),
                            photo.serverVersion,
                            now
                        )
                    )
                    SyncScheduler.enqueue(appContext)
                }
                withContext(Dispatchers.IO) {
                    deletePhotoLocalArtifacts(appContext, photo)
                }
            }
        }
    )
}
