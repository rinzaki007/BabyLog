package com.rinzaki.babylog

import org.junit.Assert.assertEquals
import org.junit.Test

class HomeAccessibilityTest {
    @Test
    fun summaryPillLabelCombinesMetricAndValueWithoutDecorativeEmoji() {
        assertEquals("喂养，3 次", summaryPillAccessibilityLabel("喂养", "3 次"))
        assertEquals("记录奶量，520 ml", summaryPillAccessibilityLabel("记录奶量", "520 ml"))
    }

    @Test
    fun homeSyncActionOffersSetupOfflineAndSyncWhenConfigured() {
        assertEquals("配置同步", homeSyncActionLabel(syncConfigured = false, syncing = false))
        assertEquals("立即同步", homeSyncActionLabel(syncConfigured = true, syncing = false))
        assertEquals("重新登录", homeSyncActionLabel(syncConfigured = true, syncing = false, authRequired = true))
        assertEquals("同步中", homeSyncActionLabel(syncConfigured = true, syncing = true))
    }

    @Test
    fun expiredCredentialsAreRecognizedAndPrioritizedInHomeSyncStatus() {
        assertEquals(true, syncRequiresAuthentication("HTTP 401: 登录凭证无效或已过期"))
        assertEquals(false, syncRequiresAuthentication("HTTP 403: 无权访问该家庭"))
        assertEquals("登录凭证已过期，请重新登录以恢复同步", homeSyncDetailStatus(true, false, "HTTP 401: expired", true))
    }

    @Test
    fun homeSyncDetailsDescribeOfflineAndFirstSyncStatesAccurately() {
        assertEquals("当前仅保存在本机", homeSyncDetailStatus(false, false, null, false))
        assertEquals("已配置家庭同步，等待首次同步", homeSyncDetailStatus(true, false, null, false))
        assertEquals("自动同步已开启", homeSyncDetailStatus(true, false, null, true))
    }

    @Test
    fun homeSyncDetailsPrioritizeActiveAndErrorStates() {
        assertEquals("正在交换本地与云端数据…", homeSyncDetailStatus(true, true, null, true))
        assertEquals("同步遇到问题，请查看下方提示", homeSyncDetailStatus(true, false, "network error", true))
    }

    @Test
    fun syncDetailsStateExplainsWhetherDetailsAreExpanded() {
        assertEquals("已展开", syncDetailsAccessibilityState(expanded = true))
        assertEquals("已收起", syncDetailsAccessibilityState(expanded = false))
    }
}
