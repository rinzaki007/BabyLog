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
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.ui.theme.BabyLogThemeStyle

@Composable
internal fun TimelineLoadingState() {
    Card(
        shape = androidx.compose.foundation.shape.RoundedCornerShape(18.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
    ) {
        Row(
            Modifier.fillMaxWidth().padding(22.dp),
            horizontalArrangement = Arrangement.Center,
            verticalAlignment = Alignment.CenterVertically
        ) {
            CircularProgressIndicator(modifier = Modifier.size(26.dp), strokeWidth = 3.dp)
            Spacer(Modifier.width(12.dp))
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("正在整理成长足迹", fontWeight = FontWeight.SemiBold)
                Text("马上就好…", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
internal fun TimelineErrorState(
    message: String,
    isLoading: Boolean,
    onRetry: () -> Unit
) {
    Card(shape = androidx.compose.foundation.shape.RoundedCornerShape(18.dp)) {
        Column(
            Modifier.fillMaxWidth().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Text("暂时无法加载成长足迹", fontWeight = FontWeight.SemiBold)
            Text(message, color = MaterialTheme.colorScheme.error)
            OutlinedButton(
                enabled = !isLoading,
                onClick = onRetry,
                modifier = Modifier.fillMaxWidth()
            ) { Text("重试") }
        }
    }
}

@Composable
internal fun TimelineEmptyStateContent(
    theme: BabyLogThemeStyle,
    title: String,
    description: String,
    onClearFilters: (() -> Unit)? = null
) {
    Card(
        shape = androidx.compose.foundation.shape.RoundedCornerShape(18.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
    ) {
        Column(
            Modifier.fillMaxWidth().padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            if (theme == BabyLogThemeStyle.DEFAULT) {
                Text("🌱", style = MaterialTheme.typography.headlineLarge)
            } else {
                ThemeCharacterIllustration(theme, Modifier.size(84.dp))
            }
            Text(title, fontWeight = FontWeight.SemiBold, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
            Text(
                description,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center
            )
            if (onClearFilters != null) {
                TextButton(onClick = onClearFilters) { Text("清除筛选，查看全部记录") }
            }
        }
    }
}
