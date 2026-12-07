package com.rinzaki.babylog

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.runtime.remember
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.data.BabyEntity
import com.rinzaki.babylog.data.BabyEventEntity
import com.rinzaki.babylog.ui.theme.BabyLogThemeStyle
import java.text.SimpleDateFormat
import java.time.LocalDate
import java.time.ZoneId
import java.util.Date
import java.util.Locale

/** Home dashboard composition; persistence and global navigation stay in the app shell. */
internal fun LazyListScope.homePageContent(
    baby: BabyEntity?, todayDate: LocalDate, editingProfile: Boolean,
    themeStyle: BabyLogThemeStyle, todayEvents: List<BabyEventEntity>,
    allEvents: List<BabyEventEntity>, feedingIntervalNow: Long,
    syncConfigured: Boolean, syncing: Boolean, syncLabel: String,
    lastSyncAt: Long, syncConsistency: String?, syncError: String?,
    pendingSyncCount: Int, conflictCount: Int, showSyncDetails: Boolean,
    onOpenSettings: () -> Unit, onEditProfile: () -> Unit,
    onSaveProfile: suspend (String, LocalDate, String?, String?, Int?, Double?, Double?) -> Unit,
    onSleepTimerComplete: (Long, Long, Int) -> Unit,
    onAddRecord: (String) -> Unit, onSelectCategory: (String) -> Unit,
    onViewAll: () -> Unit, onEventClick: (BabyEventEntity) -> Unit,
    onToggleSyncDetails: () -> Unit, onSyncNow: () -> Unit,
    onOpenSyncSettings: () -> Unit
) {
    item { HomeDashboardHeader(todayDate, themeStyle, onOpenSettings) }
    item {
        if (baby == null || editingProfile) BabyProfileEditor(baby, onSaveProfile)
        else BabyProfileCard(baby, onEditProfile)
    }
    if (baby == null) {
        item { Text("创建宝宝档案后，就可以开始记录每天的生活点滴。", color = MaterialTheme.colorScheme.onSurfaceVariant) }
    } else {
        item {
            val stageProfile = remember(baby.birthTime) { homeStageProfile(baby.birthTime) }
            val shortcuts = remember(stageProfile) { orderedHomeShortcuts(stageProfile) }
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("快捷记录", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                    Spacer(Modifier.width(7.dp))
                    Text(stageProfile.label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                shortcuts.chunked(3).forEach { rowShortcuts ->
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        rowShortcuts.forEach { shortcut ->
                            ActionCard(shortcut.emoji, shortcut.title, shortcut.subtitle, Modifier.weight(1f)) { onAddRecord(shortcut.eventType) }
                        }
                        if (rowShortcuts.size == 1) Spacer(Modifier.weight(1f))
                    }
                }
            }
        }
        item {
            val lastFeedingAt = remember(allEvents, feedingIntervalNow) {
                lastFeedingTimeToday(allEvents, feedingIntervalNow, ZoneId.systemDefault())
            }
            HomeFeedingIntervalCard(lastFeedingAt, lastFeedingAt?.let { ((feedingIntervalNow - it).coerceAtLeast(0L) / 60_000L) }) {
                onSelectCategory("喂养")
            }
        }
        item { SleepTimerCard(onSleepTimerComplete) }
        item { TodaySummary(todayEvents, onSelectCategory) }
        item { HomeTimelinePreview(todayEvents, onViewAll, onEventClick) }
        item {
            HomeSyncStatusCard(
                syncLabel = syncLabel,
                lastSyncLabel = if (lastSyncAt > 0L) SimpleDateFormat("MM-dd HH:mm", Locale.CHINA).format(Date(lastSyncAt)) else "查看详情",
                syncDetailLabel = if (!syncConfigured) "离线优先 · 数据保留在本机" else if (lastSyncAt > 0L) "上次成功：" + SimpleDateFormat("yyyy年M月d日 HH时mm分", Locale.CHINA).format(Date(lastSyncAt)) else "尚无成功同步记录",
                syncConfigured = syncConfigured, syncing = syncing, hasSuccessfulSync = lastSyncAt > 0L,
                showDetails = showSyncDetails, consistency = syncConsistency, syncError = syncError,
                pendingCount = pendingSyncCount, conflictCount = conflictCount,
                onToggleDetails = onToggleSyncDetails, onSyncNow = onSyncNow, onOpenSyncSettings = onOpenSyncSettings
            )
        }
    }
}
