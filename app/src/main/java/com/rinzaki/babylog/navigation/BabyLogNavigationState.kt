package com.rinzaki.babylog.navigation

import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.pager.PagerState
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import kotlinx.coroutines.flow.collect

@Stable
internal class BabyLogNavigationState(
    val pageListStates: List<LazyListState>,
    val pagerState: PagerState,
    initialDestination: BabyLogDestination = BabyLogDestination.HOME
) {
    var selectedDestination by mutableStateOf(initialDestination)
        private set

    val selectedIndex: Int
        get() = BabyLogDestination.entries.indexOf(selectedDestination)

    fun selectPage(index: Int) {
        destinationForPageIndex(index)?.let { selectedDestination = it }
    }

    fun onPagerSettled(page: Int) {
        destinationForPageIndex(page)?.let { selectedDestination = it }
    }
}

internal fun destinationForPageIndex(index: Int): BabyLogDestination? =
    BabyLogDestination.entries.getOrNull(index)

@Composable
internal fun rememberBabyLogNavigationState(): BabyLogNavigationState {
    val pageListStates = listOf(
        rememberLazyListState(),
        rememberLazyListState(),
        rememberLazyListState(),
        rememberLazyListState(),
        rememberLazyListState()
    )
    val pagerState = rememberPagerState(
        initialPage = BabyLogDestination.HOME.ordinal,
        pageCount = { BabyLogDestination.entries.size }
    )
    val state = remember(pageListStates, pagerState) {
        BabyLogNavigationState(pageListStates, pagerState)
    }

    LaunchedEffect(state.selectedDestination) {
        val targetPage = state.selectedIndex
        if (pagerState.currentPage != targetPage) {
            pagerState.animateScrollToPage(targetPage)
        }
    }
    LaunchedEffect(pagerState) {
        snapshotFlow { pagerState.settledPage }.collect { page -> state.onPagerSettled(page) }
    }

    return state
}
