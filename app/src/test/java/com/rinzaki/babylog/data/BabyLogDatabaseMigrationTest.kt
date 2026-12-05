package com.rinzaki.babylog.data

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.File

@RunWith(RobolectricTestRunner::class)
class BabyLogDatabaseMigrationTest {
    private val context: Context
        get() = ApplicationProvider.getApplicationContext()

    @Test
    fun migratesVersionOneRecordsToVersionSevenWithoutLosingBabyOrEvents() = runBlocking {
        val name = "migration-v1-test.db"
        context.deleteDatabase(name)
        createVersionOneDatabase(name)

        val migrated = openLatestDatabase(name)
        try {
            val dao = migrated.babyLogDao()
            val baby = dao.getBaby("baby-v1")
            val event = dao.getEvent("event-v1")

            assertEquals(7, migrated.openHelper.readableDatabase.version)
            assertNotNull(baby)
            assertEquals("旧版本宝宝", baby?.displayName)
            assertEquals(1_700_000_000_000L, baby?.birthTime)
            assertNull(baby?.sex)
            assertNull(baby?.serverVersion)
            assertNotNull(event)
            assertEquals("FEEDING", event?.eventType)
            assertEquals("{\"amountMl\":120}", event?.payloadJson)
            assertTableExists(migrated.openHelper.readableDatabase, "baby_photos")
            assertTableExists(migrated.openHelper.readableDatabase, "sync_operations")
            assertIndexExists(
                migrated.openHelper.readableDatabase,
                "index_baby_events_babyId_deletedAt_occurredAt_id"
            )
            assertIndexExists(
                migrated.openHelper.readableDatabase,
                "index_baby_photos_babyId_deletedAt_takenAt_id"
            )
        } finally {
            migrated.close()
            context.deleteDatabase(name)
        }
    }

    @Test
    fun migratesVersionFivePhotoAndPendingQueueAndCountsCloudOnlyConflictedPhotos() = runBlocking {
        val name = "migration-v5-test.db"
        context.deleteDatabase(name)
        createVersionFiveDatabase(name)

        val migrated = openLatestDatabase(name)
        try {
            val dao = migrated.babyLogDao()
            val baby = dao.getBaby("baby-v5")
            val event = dao.getEvent("event-v5")
            val photo = dao.getPhoto("photo-v5")
            val pending = dao.pendingOperations()

            assertEquals(7, migrated.openHelper.readableDatabase.version)
            assertEquals("较新版本宝宝", baby?.displayName)
            assertEquals(11L, baby?.serverVersion)
            assertEquals("SLEEP", event?.eventType)
            assertEquals(13L, event?.serverVersion)
            assertNotNull(photo)
            assertEquals("保留的照片说明", photo?.caption)
            assertEquals(17L, photo?.serverVersion)
            assertEquals(true, photo?.originalOnDevice)
            assertNull(photo?.photoMimeType)
            assertEquals(1, pending.size)
            assertEquals("event-v5", pending.single().entityId)
            assertEquals(0, dao.cloudOnlyOriginalPhotoCount())

            // Conflict-state photos still depend on the old NAS for their original.
            migrated.openHelper.writableDatabase.execSQL(
                "UPDATE baby_photos SET originalOnDevice = 0, syncStatus = 'CONFLICT' WHERE id = ?",
                arrayOf("photo-v5")
            )
            assertEquals(1, dao.cloudOnlyOriginalPhotoCount())

            // A deleted photo no longer blocks a safe identity transition.
            migrated.openHelper.writableDatabase.execSQL(
                "UPDATE baby_photos SET deletedAt = 123 WHERE id = ?",
                arrayOf("photo-v5")
            )
            assertEquals(0, dao.cloudOnlyOriginalPhotoCount())

            assertIndexExists(
                migrated.openHelper.readableDatabase,
                "index_baby_events_babyId_deletedAt_occurredAt_id"
            )
            assertIndexExists(
                migrated.openHelper.readableDatabase,
                "index_baby_photos_babyId_deletedAt_takenAt_id"
            )
            assertIndexMissing(migrated.openHelper.readableDatabase, "index_baby_events_babyId")
            assertIndexMissing(migrated.openHelper.readableDatabase, "index_baby_photos_babyId")
        } finally {
            migrated.close()
            context.deleteDatabase(name)
        }
    }

    private fun openLatestDatabase(name: String): BabyLogDatabase =
        Room.databaseBuilder(context, BabyLogDatabase::class.java, name)
            .addMigrations(
                BabyLogDatabase.MIGRATION_1_2,
                BabyLogDatabase.MIGRATION_2_3,
                BabyLogDatabase.MIGRATION_3_4,
                BabyLogDatabase.MIGRATION_4_5,
                BabyLogDatabase.MIGRATION_5_6,
                BabyLogDatabase.MIGRATION_6_7
            )
            .build()
            .also { it.openHelper.writableDatabase }

    private fun createVersionOneDatabase(name: String) {
        createLegacyDatabase(name) { db ->
            db.execSQL(
                """
                CREATE TABLE babies (
                    id TEXT NOT NULL PRIMARY KEY,
                    familyId TEXT NOT NULL,
                    displayName TEXT NOT NULL,
                    birthTime INTEGER NOT NULL,
                    createdAt INTEGER NOT NULL,
                    updatedAt INTEGER NOT NULL
                )
                """.trimIndent()
            )
            createBabyEventsTable(db)
            createLegacyEventIndices(db)
            db.execSQL(
                "INSERT INTO babies VALUES (?, ?, ?, ?, ?, ?)",
                arrayOf("baby-v1", "family-v1", "旧版本宝宝", 1_700_000_000_000L, 10L, 11L)
            )
            db.execSQL(
                """
                INSERT INTO baby_events
                    (id, babyId, eventType, occurredAt, payloadJson, createdBy, updatedAt, syncStatus, serverVersion, deletedAt)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """.trimIndent(),
                arrayOf("event-v1", "baby-v1", "FEEDING", 1_700_000_000_100L, "{\"amountMl\":120}", null, 12L, "PENDING", null, null)
            )
            db.version = 1
        }
    }

    private fun createVersionFiveDatabase(name: String) {
        createLegacyDatabase(name) { db ->
            db.execSQL(
                """
                CREATE TABLE babies (
                    id TEXT NOT NULL PRIMARY KEY,
                    familyId TEXT NOT NULL,
                    displayName TEXT NOT NULL,
                    birthTime INTEGER NOT NULL,
                    createdAt INTEGER NOT NULL,
                    updatedAt INTEGER NOT NULL,
                    sex TEXT,
                    avatarUri TEXT,
                    birthWeightGrams INTEGER,
                    birthLengthCm REAL,
                    birthHeadCircumferenceCm REAL,
                    serverVersion INTEGER
                )
                """.trimIndent()
            )
            createBabyEventsTable(db)
            createLegacyEventIndices(db)
            db.execSQL(
                """
                CREATE TABLE baby_photos (
                    id TEXT NOT NULL PRIMARY KEY,
                    babyId TEXT NOT NULL,
                    localPath TEXT NOT NULL,
                    caption TEXT,
                    takenAt INTEGER NOT NULL,
                    createdAt INTEGER NOT NULL,
                    updatedAt INTEGER NOT NULL,
                    syncStatus TEXT NOT NULL,
                    remotePath TEXT,
                    deletedAt INTEGER,
                    serverVersion INTEGER
                )
                """.trimIndent()
            )
            db.execSQL("CREATE INDEX index_baby_photos_babyId ON baby_photos(babyId)")
            db.execSQL("CREATE INDEX index_baby_photos_takenAt ON baby_photos(takenAt)")
            db.execSQL("CREATE INDEX index_baby_photos_syncStatus ON baby_photos(syncStatus)")
            db.execSQL(
                """
                CREATE TABLE sync_operations (
                    operationId TEXT NOT NULL PRIMARY KEY,
                    entityType TEXT NOT NULL,
                    entityId TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    payloadJson TEXT NOT NULL,
                    baseVersion INTEGER,
                    createdAt INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    error TEXT
                )
                """.trimIndent()
            )
            db.execSQL("CREATE INDEX index_sync_operations_createdAt ON sync_operations(createdAt)")
            db.execSQL("CREATE INDEX index_sync_operations_status ON sync_operations(status)")
            db.execSQL(
                """
                INSERT INTO babies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """.trimIndent(),
                arrayOf("baby-v5", "family-v5", "较新版本宝宝", 1_700_000_000_000L, 10L, 11L, "男", null, 3200, 50.0, 34.0, 11L)
            )
            db.execSQL(
                """
                INSERT INTO baby_events
                    (id, babyId, eventType, occurredAt, payloadJson, createdBy, updatedAt, syncStatus, serverVersion, deletedAt)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """.trimIndent(),
                arrayOf("event-v5", "baby-v5", "SLEEP", 1_700_000_000_100L, "{}", "device", 12L, "SYNCED", 13L, null)
            )
            db.execSQL(
                """
                INSERT INTO baby_photos
                    (id, babyId, localPath, caption, takenAt, createdAt, updatedAt, syncStatus, remotePath, deletedAt, serverVersion)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """.trimIndent(),
                arrayOf("photo-v5", "baby-v5", "/photos/original.jpg", "保留的照片说明", 1_700_000_000_200L, 13L, 14L, "SYNCED", "/api/photos/photo-v5", null, 17L)
            )
            db.execSQL(
                """
                INSERT INTO sync_operations
                    (operationId, entityType, entityId, operation, payloadJson, baseVersion, createdAt, status, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """.trimIndent(),
                arrayOf("operation-v5", "event", "event-v5", "upsert", "{}", 12L, 15L, "PENDING", null)
            )
            db.version = 5
        }
    }

    private fun createBabyEventsTable(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE baby_events (
                id TEXT NOT NULL PRIMARY KEY,
                babyId TEXT NOT NULL,
                eventType TEXT NOT NULL,
                occurredAt INTEGER NOT NULL,
                payloadJson TEXT NOT NULL,
                createdBy TEXT,
                updatedAt INTEGER NOT NULL,
                syncStatus TEXT NOT NULL,
                serverVersion INTEGER,
                deletedAt INTEGER
            )
            """.trimIndent()
        )
    }

    private fun createLegacyEventIndices(db: SQLiteDatabase) {
        db.execSQL("CREATE INDEX index_baby_events_babyId ON baby_events(babyId)")
        db.execSQL("CREATE INDEX index_baby_events_occurredAt ON baby_events(occurredAt)")
        db.execSQL("CREATE INDEX index_baby_events_syncStatus ON baby_events(syncStatus)")
    }

    private fun createLegacyDatabase(name: String, create: (SQLiteDatabase) -> Unit) {
        val file: File = context.getDatabasePath(name)
        file.parentFile?.mkdirs()
        val legacy = SQLiteDatabase.openOrCreateDatabase(file, null)
        try {
            create(legacy)
        } finally {
            legacy.close()
        }
    }

    private fun assertTableExists(db: androidx.sqlite.db.SupportSQLiteDatabase, table: String) {
        db.query(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            arrayOf(table)
        ).use { assertTrue(it.moveToFirst()) }
    }

    private fun assertIndexExists(db: androidx.sqlite.db.SupportSQLiteDatabase, index: String) {
        db.query(
            "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
            arrayOf(index)
        ).use { assertTrue(it.moveToFirst()) }
    }

    private fun assertIndexMissing(db: androidx.sqlite.db.SupportSQLiteDatabase, index: String) {
        db.query(
            "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
            arrayOf(index)
        ).use { assertFalse(it.moveToFirst()) }
    }
}
