package com.rinzaki.babylog.navigation

import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.Photo
import androidx.compose.material.icons.filled.ShowChart
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.ui.theme.BabyLogThemeStyle
import com.rinzaki.babylog.navigation.adaptiveNavigationBarHeightDp

@Composable
fun BabyLogNavigationBar(selectedIndex: Int, themeStyle: BabyLogThemeStyle = BabyLogThemeStyle.DEFAULT, onSelect: (Int) -> Unit) {
    val fontScale = LocalDensity.current.fontScale
    NavigationBar(
        modifier = Modifier.navigationBarsPadding().height(adaptiveNavigationBarHeightDp(fontScale).dp),
        containerColor = MaterialTheme.colorScheme.surface,
        tonalElevation = 0.dp,
        windowInsets = WindowInsets(0.dp)
    ) {
        BabyLogDestination.entries.forEachIndexed { index, destination ->
            NavigationBarItem(
                selected = selectedIndex == index,
                onClick = { onSelect(index) },
                icon = {
                    if (themeStyle != BabyLogThemeStyle.DEFAULT) {
                        Text(
                            text = when (destination) {
                                BabyLogDestination.HOME -> if (themeStyle == BabyLogThemeStyle.KOALA) "🐨" else "🐾"
                                BabyLogDestination.RECORDS -> if (themeStyle == BabyLogThemeStyle.KOALA) "🥛" else "🍼"
                                BabyLogDestination.GROWTH -> if (themeStyle == BabyLogThemeStyle.KOALA) "🌿" else "🌱"
                                BabyLogDestination.ALBUM -> if (themeStyle == BabyLogThemeStyle.KOALA) "🌳" else "📷"
                                BabyLogDestination.VACCINE -> if (themeStyle == BabyLogThemeStyle.KOALA) "🌼" else "💉"
                            },
                            style = MaterialTheme.typography.titleMedium,
                            modifier = Modifier.clearAndSetSemantics {}
                        )
                    } else {
                        Icon(
                            imageVector = when (destination) {
                                BabyLogDestination.HOME -> Icons.Filled.Home
                                BabyLogDestination.RECORDS -> Icons.Filled.Add
                                BabyLogDestination.GROWTH -> Icons.Filled.ShowChart
                                BabyLogDestination.ALBUM -> Icons.Filled.Photo
                                BabyLogDestination.VACCINE -> Icons.Filled.Favorite
                            },
                            contentDescription = null
                        )
                    }
                },
                label = {
                    Text(
                        destination.label,
                        style = MaterialTheme.typography.labelMedium.copy(
                            fontWeight = if (selectedIndex == index) FontWeight.SemiBold else FontWeight.Medium
                        ),
                        maxLines = 1
                    )
                }
            )
        }
    }
}
