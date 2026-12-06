package com.rinzaki.babylog

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

/** Presentation for loading the next page of the daily timeline. */
@Composable
internal fun TimelineLoadMoreError(
    message: String,
    isLoading: Boolean,
    onRetry: () -> Unit
) {
    Card(shape = androidx.compose.foundation.shape.RoundedCornerShape(18.dp)) {
        Column(
            Modifier.fillMaxWidth().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Text("加载更多记录失败", fontWeight = FontWeight.SemiBold)
            Text(message, color = MaterialTheme.colorScheme.error)
            OutlinedButton(
                enabled = !isLoading,
                onClick = onRetry,
                modifier = Modifier.fillMaxWidth()
            ) { Text("重试加载更多") }
        }
    }
}

@Composable
internal fun TimelineLoadMoreButton(
    isLoading: Boolean,
    displayedCount: Int,
    totalCount: Int,
    onClick: () -> Unit
) {
    OutlinedButton(
        enabled = !isLoading,
        onClick = onClick,
        modifier = Modifier.fillMaxWidth()
    ) {
        if (isLoading) {
            CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
            Spacer(Modifier.width(8.dp))
            Text("正在加载…")
        } else {
            Text("加载更多记录（已显示 $displayedCount / $totalCount）")
        }
    }
}

@Composable
internal fun TimelineEndOfListLabel(count: Int) {
    Text(
        "已经到底啦 · 共 $count 条记录",
        modifier = Modifier.fillMaxWidth().padding(vertical = 12.dp),
        textAlign = TextAlign.Center,
        style = MaterialTheme.typography.labelMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant
    )
}
