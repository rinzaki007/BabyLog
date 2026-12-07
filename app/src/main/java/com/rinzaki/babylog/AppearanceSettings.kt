package com.rinzaki.babylog

import android.content.ComponentName
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.foundation.rememberScrollState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.ui.theme.BabyLogTheme
import com.rinzaki.babylog.ui.theme.BabyLogThemeStyle

internal fun launcherComponentEnabledStates(style: BabyLogThemeStyle): List<Boolean> =
    BabyLogThemeStyle.entries.map { it == style }

internal fun updateLauncherIcon(context: Context, style: BabyLogThemeStyle) {
    val packageManager = context.packageManager
    val components = listOf(
        ComponentName(context, "${context.packageName}.DefaultLauncher"),
        ComponentName(context, "${context.packageName}.CapybaraLauncher"),
        ComponentName(context, "${context.packageName}.KoalaLauncher")
    )
    val states = launcherComponentEnabledStates(style)
    val currentStates = components.mapIndexed { index, component ->
        val componentState = packageManager.getComponentEnabledSetting(component)
        componentState == PackageManager.COMPONENT_ENABLED_STATE_ENABLED ||
            (index == 0 && componentState == PackageManager.COMPONENT_ENABLED_STATE_DEFAULT)
    }
    if (currentStates == states) return

    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
        packageManager.setComponentEnabledSettings(
            components.mapIndexed { index, component ->
                PackageManager.ComponentEnabledSetting(
                    component,
                    if (states[index]) PackageManager.COMPONENT_ENABLED_STATE_ENABLED
                    else PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                    PackageManager.DONT_KILL_APP
                )
            }
        )
    } else {
        val selectedIndex = states.indexOf(true)
        packageManager.setComponentEnabledSetting(
            components[selectedIndex], PackageManager.COMPONENT_ENABLED_STATE_ENABLED, PackageManager.DONT_KILL_APP
        )
        components.forEachIndexed { index, component ->
            if (index != selectedIndex) packageManager.setComponentEnabledSetting(
                component, PackageManager.COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP
            )
        }
    }
}

@Composable
internal fun AppearanceSettingsCard(
    selectedStyle: BabyLogThemeStyle,
    onSelectStyle: (BabyLogThemeStyle) -> Unit
) {
    var showPicker by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        MoreSectionHeader("外观与皮肤", "选择喜欢的 BabyLog 风格，切换后立即生效", selectedStyle)
        Card(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(20.dp),
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(16.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                if (selectedStyle == BabyLogThemeStyle.DEFAULT) Text("🎨", style = MaterialTheme.typography.headlineLarge)
                else ThemeCharacterIllustration(selectedStyle, Modifier.size(52.dp))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text(selectedStyle.displayName, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text(
                        when (selectedStyle) {
                            BabyLogThemeStyle.DEFAULT -> "保留 BabyLog 原有的温暖简洁风格"
                            BabyLogThemeStyle.CAPYBARA -> "奶油米色 · 焦糖棕 · 卡皮巴拉桌面图标"
                            BabyLogThemeStyle.KOALA -> "桉树绿 · 雾霾蓝 · 考拉桌面图标"
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                TextButton(onClick = { showPicker = true }) { Text("更换") }
            }
        }
    }
    if (showPicker) {
        AlertDialog(
            onDismissRequest = { showPicker = false },
            title = { Text("选择 App 主题") },
            text = {
                Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    ThemePreviewOption(
                        title = "默认主题",
                        style = BabyLogThemeStyle.DEFAULT,
                        subtitle = "原有暖色风格",
                        selected = selectedStyle == BabyLogThemeStyle.DEFAULT,
                        onClick = { onSelectStyle(BabyLogThemeStyle.DEFAULT); showPicker = false }
                    )
                    ThemePreviewOption(
                        title = "卡皮巴拉主题",
                        style = BabyLogThemeStyle.CAPYBARA,
                        subtitle = "奶油米色、焦糖棕与自然绿",
                        selected = selectedStyle == BabyLogThemeStyle.CAPYBARA,
                        onClick = { onSelectStyle(BabyLogThemeStyle.CAPYBARA); showPicker = false }
                    )
                    ThemePreviewOption(
                        title = "考拉主题",
                        style = BabyLogThemeStyle.KOALA,
                        subtitle = "桉树绿、雾霾蓝与奶油白",
                        selected = selectedStyle == BabyLogThemeStyle.KOALA,
                        onClick = { onSelectStyle(BabyLogThemeStyle.KOALA); showPicker = false }
                    )
                }
            },
            confirmButton = { TextButton(onClick = { showPicker = false }) { Text("完成") } }
        )
    }
}

@Composable
private fun ThemePreviewOption(
    title: String,
    style: BabyLogThemeStyle,
    subtitle: String,
    selected: Boolean,
    onClick: () -> Unit
) {
    BabyLogTheme(style = style) {
        Card(
            onClick = onClick,
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(18.dp),
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
            elevation = CardDefaults.cardElevation(defaultElevation = if (selected) 2.dp else 0.dp)
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    RadioButton(selected = selected, onClick = onClick)
                    if (style == BabyLogThemeStyle.DEFAULT) {
                        Text("🎨", style = MaterialTheme.typography.headlineMedium)
                    } else {
                        ThemeCharacterIllustration(style, Modifier.size(48.dp))
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                        Text(
                            subtitle,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    if (selected) {
                        Text(
                            "当前",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.primary,
                            fontWeight = FontWeight.Bold
                        )
                    }
                }
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(13.dp),
                    color = MaterialTheme.colorScheme.surfaceVariant
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth().padding(10.dp),
                        verticalArrangement = Arrangement.spacedBy(7.dp)
                    ) {
                        Text(
                            "今天也要好好记录",
                            style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.onSurface,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            "每一份日常，都值得被温柔收藏",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Surface(
                                shape = RoundedCornerShape(9.dp),
                                color = MaterialTheme.colorScheme.primary,
                                contentColor = MaterialTheme.colorScheme.onPrimary
                            ) {
                                Text(
                                    "主要操作",
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                                    style = MaterialTheme.typography.labelMedium,
                                    fontWeight = FontWeight.SemiBold
                                )
                            }
                            Surface(
                                shape = RoundedCornerShape(9.dp),
                                color = MaterialTheme.colorScheme.secondaryContainer,
                                contentColor = MaterialTheme.colorScheme.onSecondaryContainer
                            ) {
                                Text(
                                    "辅助信息",
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                                    style = MaterialTheme.typography.labelMedium
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}
