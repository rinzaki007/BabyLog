package com.rinzaki.babylog

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.navigation.recordTypePickerColumnCount

private data class RecordTypeOption(
    val type: String,
    val icon: String,
    val title: String,
    val description: String
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun RecordTypePickerSheet(
    onDismiss: () -> Unit,
    onSelect: (String) -> Unit
) {
    val options = listOf(
        RecordTypeOption("FEEDING", "🍼", "喂养", "记录本次奶量"),
        RecordTypeOption("DIAPER", "🧷", "日常护理", "记录小便与大便"),
        RecordTypeOption("SLEEP", "🌙", "睡眠", "记录入睡与时长"),
        RecordTypeOption("TEMPERATURE", "🌡️", "体温记录", "记录体温变化"),
        RecordTypeOption("SOLID_FOOD", "🥣", "辅食", "记录食物与进食情况"),
        RecordTypeOption("SUPPLEMENT", "💊", "补充", "记录维生素及其他补充"),
        RecordTypeOption("GROWTH", "📏", "成长测量", "记录体重、身长和头围")
    )

    ModalBottomSheet(onDismissRequest = onDismiss) {
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val columns = recordTypePickerColumnCount(maxWidth.value, LocalDensity.current.fontScale)
            Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = 20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text("添加一条记录", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                    Text(
                        "选择记录类型，直接填写内容",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                TextButton(onClick = onDismiss) { Text("取消") }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            options.chunked(columns).forEach { rowOptions ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    rowOptions.forEach { option ->
                        Card(
                            onClick = { onSelect(option.type) },
                            modifier = Modifier.weight(1f).heightIn(min = 76.dp),
                            shape = RoundedCornerShape(16.dp),
                            colors = CardDefaults.cardColors(
                                containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.48f)
                            )
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(option.icon, style = MaterialTheme.typography.titleLarge)
                                Spacer(Modifier.width(9.dp))
                                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                    Text(option.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                                    Text(
                                        option.description,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                }
                            }
                        }
                    }
                    if (rowOptions.size < columns) Spacer(Modifier.weight(1f))
                }
            }
            }
        }
    }
}
