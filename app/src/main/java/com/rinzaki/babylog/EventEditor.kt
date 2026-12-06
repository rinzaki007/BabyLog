package com.rinzaki.babylog

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.rinzaki.babylog.data.BabyEventEntity
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

@Composable
@OptIn(ExperimentalMaterial3Api::class)
internal fun EventEditor(eventType: String, existing: BabyEventEntity? = null, onDismiss: () -> Unit, saving: Boolean = false, onSave: (String, JSONObject, Long, Boolean, (Boolean) -> Unit) -> Unit) {
    val context = LocalContext.current.applicationContext
    val editorStateKey = existing?.id ?: "new"
    val initialPayload = remember(editorStateKey) { runCatching { JSONObject(existing?.payloadJson ?: "{}") }.getOrElse { JSONObject() } }
    val existingFeedingMethod = initialPayload.optString("method", "配方奶").ifBlank { "配方奶" }
    val enabledFeedingMethods = remember { FeedingPreferences.enabledMethods(context) }
    val feedingOptions = remember(editorStateKey, enabledFeedingMethods) {
        (enabledFeedingMethods + if (existing != null && existingFeedingMethod in listOf("母乳", "配方奶", "混合喂养")) listOf(existingFeedingMethod) else emptyList())
            .distinct().ifEmpty { listOf("配方奶") }
    }
    val defaultFeedingMethod = remember(editorStateKey, feedingOptions) {
        resolveDefaultFeedingMethod(
            if (existing == null) null else existingFeedingMethod,
            FeedingPreferences.lastMethod(context),
            feedingOptions
        )
    }
    val initialTime = remember(editorStateKey) {
        existing?.occurredAt?.let { java.time.Instant.ofEpochMilli(it).atZone(ZoneId.systemDefault()).toLocalDateTime() } ?: LocalDateTime.now()
    }
    var date by remember(existing?.id) { mutableStateOf(initialTime.toLocalDate()) }
    var hour by remember(existing?.id) { mutableStateOf(initialTime.hour) }
    var minute by remember(existing?.id) { mutableStateOf(initialTime.minute) }
    var amountText by remember(editorStateKey, defaultFeedingMethod) {
        mutableStateOf(if (existing == null) FeedingPreferences.lastAmountMl(context, defaultFeedingMethod) else initialPayload.optInt("amountMl").takeIf { it > 0 }?.toString().orEmpty())
    }
    var feedingMethod by remember(editorStateKey) { mutableStateOf(defaultFeedingMethod) }
    var breastMinutes by remember(editorStateKey) {
        mutableStateOf(if (existing == null) FeedingPreferences.lastBreastMinutes(context) else initialPayload.optInt("breastMinutes").takeIf { it > 0 }?.toString().orEmpty())
    }
    var urine by remember(existing?.id) { mutableStateOf(if (existing == null) RecordPreferences.getBoolean(context, RecordPreferences.DIAPER_URINE, true) else initialPayload.optBoolean("urine")) }
    var stool by remember(existing?.id) { mutableStateOf(if (existing == null) RecordPreferences.getBoolean(context, RecordPreferences.DIAPER_STOOL, false) else initialPayload.optBoolean("stool")) }
    var stoolShape by remember(existing?.id) {
        mutableStateOf(
            initialPayload.optString("stoolShape", if (existing == null) RecordPreferences.get(context, RecordPreferences.DIAPER_SHAPE, "糊状") else "糊状")
                .let { if (it == "软便") "成形" else it }
        )
    }
    var stoolColor by remember(existing?.id) {
        mutableStateOf(
            initialPayload.optString("stoolColor", if (existing == null) RecordPreferences.get(context, RecordPreferences.DIAPER_COLOR, "黄色") else "黄色")
                .let { if (it == "棕色") "其他" else if (it in listOf("黄色", "绿色", "红色", "其他")) it else "其他" }
        )
    }
    var stoolAmount by remember(existing?.id) { mutableStateOf(initialPayload.optString("stoolAmount", if (existing == null) RecordPreferences.get(context, RecordPreferences.DIAPER_AMOUNT, "中量") else "中量")) }
    var sleepMinutesText by remember(existing?.id) { mutableStateOf((if (existing == null) RecordPreferences.get(context, RecordPreferences.SLEEP_DURATION, "60").toIntOrNull() ?: 60 else initialPayload.optInt("durationMinutes", 60)).toString()) }
    var weightKg by remember(existing?.id) { mutableStateOf(initialPayload.optInt("weightGrams").takeIf { it > 0 }?.div(1000.0)?.toString().orEmpty()) }
    var lengthCm by remember(existing?.id) { mutableStateOf(initialPayload.optDouble("lengthCm").takeIf { it > 0 }?.toString().orEmpty()) }
    var headCm by remember(existing?.id) { mutableStateOf(initialPayload.optDouble("headCircumferenceCm").takeIf { it > 0 }?.toString().orEmpty()) }
    var temperatureC by remember(existing?.id) { mutableStateOf(initialPayload.optDouble("temperatureC").let { value -> if (value > 0) value.toString() else "" }) }
    var temperatureMethod by remember(existing?.id) { mutableStateOf(initialPayload.optString("measurementMethod", "腋温").ifBlank { "腋温" }) }
    val savedSupplementName = initialPayload.optString("supplementName", if (existing == null) RecordPreferences.get(context, RecordPreferences.SUPPLEMENT_NAME, "维生素AD") else "维生素AD")
    var supplementName by remember(existing?.id) { mutableStateOf(if (savedSupplementName in supplementPresets) savedSupplementName else "其他") }
    var customSupplementName by remember(existing?.id) { mutableStateOf(savedSupplementName.takeIf { it !in supplementPresets } ?: "") }
    var supplementAmount by remember(existing?.id) { mutableStateOf(initialPayload.optString("amount")) }
    var supplementUnit by remember(existing?.id) { mutableStateOf(initialPayload.optString("unit", if (existing == null) RecordPreferences.get(context, RecordPreferences.SUPPLEMENT_UNIT, "滴") else "滴")) }
    val savedFoodName = initialPayload.optString("foodName", if (existing == null) RecordPreferences.get(context, RecordPreferences.FOOD_NAME, "米粉") else "米粉")
    var foodName by remember(existing?.id) { mutableStateOf(if (savedFoodName in solidFoodPresets) savedFoodName else "其他") }
    var customFoodName by remember(existing?.id) { mutableStateOf(savedFoodName.takeIf { it !in solidFoodPresets } ?: "") }
    var foodAmount by remember(existing?.id) { mutableStateOf(initialPayload.optString("amount")) }
    var foodUnit by remember(existing?.id) { mutableStateOf(initialPayload.optString("unit", if (existing == null) RecordPreferences.get(context, RecordPreferences.FOOD_UNIT, "g") else "g")) }
    var foodStatus by remember(existing?.id) { mutableStateOf(initialPayload.optString("eatingStatus", if (existing == null) RecordPreferences.get(context, RecordPreferences.FOOD_STATUS, "正常") else "正常")) }
    var foodCategory by remember(existing?.id) { mutableStateOf(initialPayload.optString("foodCategory", if (existing == null) RecordPreferences.get(context, RecordPreferences.FOOD_CATEGORY, "未分类") else "未分类")) }
    var foodStage by remember(existing?.id) { mutableStateOf(initialPayload.optString("foodStage", if (existing == null) RecordPreferences.get(context, RecordPreferences.FOOD_STAGE, "首次尝试") else "未标记")) }
    var foodReaction by remember(existing?.id) { mutableStateOf(initialPayload.optString("foodReaction", if (existing == null) RecordPreferences.get(context, RecordPreferences.FOOD_REACTION, "待观察") else "未记录")) }
    var foodReactionNote by remember(existing?.id) { mutableStateOf(initialPayload.optString("foodReactionNote")) }
    var note by remember(existing?.id) { mutableStateOf(initialPayload.optString("note")) }
    var milestoneTitle by remember(existing?.id) { mutableStateOf(initialPayload.optString("milestoneTitle")) }
    val milestoneId = remember(existing?.id) { initialPayload.optString("milestoneId") }
    var error by remember { mutableStateOf<String?>(null) }
    var hasAttemptedSubmit by remember { mutableStateOf(false) }
    var showEventTimePicker by remember { mutableStateOf(false) }
    val title = when (eventType) { "FEEDING" -> "喂养记录"; "SOLID_FOOD" -> "辅食记录"; "DIAPER" -> "日常护理"; "SLEEP" -> "睡眠记录"; "SUPPLEMENT" -> "补充记录"; "MILESTONE" -> "成长里程碑"; "TEMPERATURE" -> "体温记录"; else -> "成长记录" }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ) {
        Column(
            Modifier.fillMaxWidth().navigationBarsPadding().imePadding().padding(horizontal = 18.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(title, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                TextButton(onClick = onDismiss) { Text("关闭") }
            }
            HorizontalDivider()
            error?.let { message ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(12.dp),
                    color = MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.72f),
                    contentColor = MaterialTheme.colorScheme.onErrorContainer
                ) {
                    Text(
                        message,
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp),
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.Medium
                    )
                }
            }
            Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Card(
                    onClick = { showEventTimePicker = true },
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(16.dp),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.38f)
                    )
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(
                            modifier = Modifier.weight(1f),
                            verticalArrangement = Arrangement.spacedBy(3.dp)
                        ) {
                            Text("发生时间", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text(
                                date.format(DateTimeFormatter.ofPattern("yyyy年M月d日", Locale.CHINA)) + " · %02d时%02d分".format(hour, minute),
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.onSurface
                            )
                            Text("点击调整日期和时间", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Text("调整", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary)
                    }
                }
                when (eventType) {
                    "FEEDING" -> {
                        if (feedingOptions.size > 1) {
                            Card(
                                modifier = Modifier.fillMaxWidth(),
                                shape = RoundedCornerShape(18.dp),
                                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                            ) {
                                Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Text("喂养方式", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                    SelectionRow(feedingOptions, feedingMethod) { feedingMethod = it }
                                }
                            }
                        }
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("奶量", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                // Keep the familiar 300 ml range while preserving any larger
                                // existing/preferred amount instead of silently truncating it.
                                val selectedMilkMl = amountText.toIntOrNull()?.coerceAtLeast(5) ?: 120
                                val milkAdjustMax = maxOf(300, (((selectedMilkMl.toLong() + 4L) / 5L) * 5L).coerceAtMost(Int.MAX_VALUE.toLong() - 4L).toInt())
                                Row(verticalAlignment = Alignment.Bottom) {
                                    Text(if (feedingMethod == "母乳") "奶量（可选）" else "本次奶量", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
                                    Text("$selectedMilkMl ml", style = MaterialTheme.typography.headlineSmall, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
                                }
                                Text("快捷奶量 · ml", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                SelectionRow(
                                    options = listOf("30", "60", "90", "120", "150", "180", "210", "240").map { "$it ml" },
                                    selected = "$selectedMilkMl ml"
                                ) { selected -> amountText = selected.removeSuffix(" ml") }
                                val milkAmountInputInvalid = isMilkAmountInputInvalid(amountText)
                                val feedingAmountMissing = hasAttemptedSubmit &&
                                    isFeedingAmountMissing(feedingMethod, amountText, breastMinutes)
                                OutlinedTextField(
                                    value = amountText,
                                    onValueChange = { raw -> amountText = sanitizeMilkAmountInput(raw) },
                                    modifier = Modifier.fillMaxWidth(),
                                    label = { Text(if (feedingMethod == "母乳") "直接输入奶量（ml，可选）" else "直接输入奶量（ml）") },
                                    isError = milkAmountInputInvalid || feedingAmountMissing,
                                    supportingText = {
                                        Text(
                                            when {
                                                milkAmountInputInvalid -> "奶量需填写 1–1000 ml"
                                                feedingAmountMissing && feedingMethod == "母乳" -> "请填写奶量或下方的亲喂时长"
                                                feedingAmountMissing -> "请输入本次奶量"
                                                else -> "可输入 1–1000 ml，也可使用快捷档位或下方按钮调整。"
                                            }
                                        )
                                    },
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                                    singleLine = true
                                )
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                                ) {
                                    AdjustValueButton(
                                        symbol = "−",
                                        description = "减少",
                                        delta = -1,
                                        enabled = selectedMilkMl > 5,
                                        onAdjust = { delta -> amountText = adjustMilkAmount(selectedMilkMl, delta, milkAdjustMax).toString() },
                                        modifier = Modifier.weight(1f)
                                    )
                                    AdjustValueButton(
                                        symbol = "+",
                                        description = "增加",
                                        delta = 1,
                                        enabled = selectedMilkMl < milkAdjustMax,
                                        onAdjust = { delta -> amountText = adjustMilkAmount(selectedMilkMl, delta, milkAdjustMax).toString() },
                                        modifier = Modifier.weight(1f)
                                    )
                                }
                                Text(
                                    "短按调整 1 ml · 长按连续调整 5 ml",
                                    modifier = Modifier.fillMaxWidth(),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                                Text(
                                    if (feedingMethod == "母乳") "亲喂可不填写奶量；瓶喂母乳可按需调整。" else "奶量范围 5–${milkAdjustMax} ml，支持逐毫升精细调整。",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        }
                        if (feedingMethod != "配方奶") {
                            Card(
                                modifier = Modifier.fillMaxWidth(),
                                shape = RoundedCornerShape(18.dp),
                                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                            ) {
                                Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Text("亲喂时长", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                    val breastMinutesMissing = hasAttemptedSubmit &&
                                        isBreastMinutesMissing(feedingMethod, amountText, breastMinutes)
                                    OutlinedTextField(
                                        value = breastMinutes,
                                        onValueChange = { raw -> breastMinutes = raw.filter(Char::isDigit).take(3) },
                                        modifier = Modifier.fillMaxWidth(),
                                        label = { Text("时长（分钟，可选）") },
                                        isError = breastMinutesMissing,
                                        supportingText = {
                                            Text(
                                                if (breastMinutesMissing) "请填写亲喂时长，或在上方填写奶量"
                                                else "记录亲喂时间；也可以只填写奶量。"
                                            )
                                        },
                                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                                        singleLine = true
                                    )
                                    Text("常用时长 · 分钟", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    SelectionRow(listOf("5", "10", "15", "20", "30"), breastMinutes) { breastMinutes = it }
                                }
                            }
                        }
                    }
                    "DIAPER" -> {
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("护理情况", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    if (urine) FilledTonalButton(onClick = { urine = false }, modifier = Modifier.weight(1f).heightIn(min = 48.dp)) { Text("✓ 有小便") }
                                    else OutlinedButton(onClick = { urine = true }, modifier = Modifier.weight(1f).heightIn(min = 48.dp)) { Text("有小便") }
                                    if (stool) FilledTonalButton(onClick = { stool = false }, modifier = Modifier.weight(1f).heightIn(min = 48.dp)) { Text("✓ 有大便") }
                                    else OutlinedButton(onClick = { stool = true }, modifier = Modifier.weight(1f).heightIn(min = 48.dp)) { Text("有大便") }
                                }
                                val diaperSelectionInvalid = isDiaperSelectionInvalid(urine, stool)
                                Text(
                                    if (diaperSelectionInvalid) "请至少选择一项护理情况"
                                    else "可同时选择小便和大便；至少选择一项。",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = if (diaperSelectionInvalid) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        }
                        if (stool) {
                            Card(
                                modifier = Modifier.fillMaxWidth(),
                                shape = RoundedCornerShape(18.dp),
                                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                            ) {
                                Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Text("大便情况", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                    Text("性状", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    SelectionRow(listOf("稀水样", "糊状", "成形", "干硬"), stoolShape) { stoolShape = it }
                                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                                    Text("颜色", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    SelectionRow(listOf("黄色", "绿色", "红色", "棕色/其他"), if (stoolColor == "其他") "棕色/其他" else stoolColor) { stoolColor = if (it == "棕色/其他") "其他" else it }
                                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                                    Text("大便量", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    SelectionRow(listOf("少量", "中量", "大量"), stoolAmount) { stoolAmount = it }
                                }
                            }
                        }
                    }
                    "SLEEP" -> {
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("睡眠时长", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                val selectedSleepMinutes = sleepMinutesText.toIntOrNull()?.coerceIn(10, 720) ?: 60
                                val sleepPresets = listOf(
                                    "30 分" to 30,
                                    "1 小时" to 60,
                                    "1.5 小时" to 90,
                                    "2 小时" to 120,
                                    "3 小时" to 180,
                                    "4 小时" to 240,
                                    "6 小时" to 360,
                                    "8 小时" to 480
                                )
                                Row(verticalAlignment = Alignment.Bottom) {
                                    Text("本次睡眠时长", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
                                    Text(
                                        if (selectedSleepMinutes >= 60) "${selectedSleepMinutes / 60}小时${selectedSleepMinutes % 60}分" else "${selectedSleepMinutes}分钟",
                                        style = MaterialTheme.typography.headlineSmall,
                                        color = MaterialTheme.colorScheme.primary,
                                        fontWeight = FontWeight.Bold
                                    )
                                }
                                Text("常用时长", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                SelectionRow(
                                    options = sleepPresets.map { it.first },
                                    selected = sleepPresets.firstOrNull { it.second == selectedSleepMinutes }?.first.orEmpty()
                                ) { preset ->
                                    sleepMinutesText = sleepPresets.first { it.first == preset }.second.toString()
                                }
                                val sleepDurationInputInvalid = isSleepDurationInputInvalid(sleepMinutesText)
                                OutlinedTextField(
                                    value = sleepMinutesText,
                                    onValueChange = { raw -> sleepMinutesText = raw.filter(Char::isDigit).take(3) },
                                    modifier = Modifier.fillMaxWidth(),
                                    label = { Text("自定义时长（分钟）") },
                                    isError = sleepDurationInputInvalid,
                                    supportingText = {
                                        Text(
                                            if (sleepDurationInputInvalid) "睡眠时长需填写 10–720 分钟"
                                            else "可直接输入 10–720 分钟，也可使用下方按钮微调。"
                                        )
                                    },
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                                    singleLine = true
                                )
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                                ) {
                                    AdjustValueButton(
                                        symbol = "−",
                                        description = "减少",
                                        delta = -1,
                                        enabled = selectedSleepMinutes > 10,
                                        onAdjust = { delta -> sleepMinutesText = adjustSleepDuration(selectedSleepMinutes, delta).toString() },
                                        modifier = Modifier.weight(1f)
                                    )
                                    AdjustValueButton(
                                        symbol = "+",
                                        description = "增加",
                                        delta = 1,
                                        enabled = selectedSleepMinutes < 720,
                                        onAdjust = { delta -> sleepMinutesText = adjustSleepDuration(selectedSleepMinutes, delta).toString() },
                                        modifier = Modifier.weight(1f)
                                    )
                                }
                                Text("短按调整 1 分钟 · 长按连续调整 5 分钟 · 范围 10 分钟至 12 小时", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                    "SOLID_FOOD" -> {
                        SolidFoodEditorFields(
                            foodName = foodName,
                            onFoodNameChange = { foodName = it; if (it != "其他") customFoodName = "" },
                            customFoodName = customFoodName,
                            onCustomFoodNameChange = { customFoodName = it },
                            foodAmount = foodAmount,
                            onFoodAmountChange = { foodAmount = it },
                            foodUnit = foodUnit,
                            onFoodUnitChange = { foodUnit = it },
                            foodCategory = foodCategory,
                            onFoodCategoryChange = { foodCategory = it },
                            foodStage = foodStage,
                            onFoodStageChange = { foodStage = it },
                            foodStatus = foodStatus,
                            onFoodStatusChange = { foodStatus = it },
                            foodReaction = foodReaction,
                            onFoodReactionChange = {
                                foodReaction = it
                                if (it != "出现不适") foodReactionNote = ""
                            },
                            foodReactionNote = foodReactionNote,
                            onFoodReactionNoteChange = { foodReactionNote = it },
                            showRequiredNameError = hasAttemptedSubmit
                        )
                    }
                    "SUPPLEMENT" -> {
                        Text("补充项目", fontWeight = FontWeight.SemiBold)
                        SelectionRow(supplementPresets, supplementName) {
                            supplementName = it
                            supplementUnit = supplementDefaultUnit(it)
                            if (it != "其他") customSupplementName = ""
                        }
                        if (supplementName == "其他") {
                            val customSupplementNameInvalid = hasAttemptedSubmit && customSupplementName.isBlank()
                            OutlinedTextField(
                                value = customSupplementName,
                                onValueChange = { customSupplementName = it.take(30) },
                                modifier = Modifier.fillMaxWidth(),
                                label = { Text("项目名称") },
                                isError = customSupplementNameInvalid,
                                supportingText = {
                                    if (customSupplementNameInvalid) Text("请输入补充项目名称")
                                },
                                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                                singleLine = true
                            )
                        }
                        Text("补充数量（可选）", fontWeight = FontWeight.SemiBold)
                        val supplementAmountInvalid = isOptionalRecordAmountInvalid(supplementAmount, "补充数量", 100000.0)
                        OutlinedTextField(
                            value = supplementAmount,
                            onValueChange = { raw -> supplementAmount = raw.filter { it.isDigit() || it == '.' }.take(8) },
                            modifier = Modifier.fillMaxWidth(),
                            label = { Text("数量") },
                            isError = supplementAmountInvalid,
                            supportingText = {
                                Text(if (supplementAmountInvalid) "请输入大于 0 且不超过 100000 的有效数量" else "可留空；填写时需大于 0，最多 100000")
                            },
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Done),
                            singleLine = true
                        )
                        Text("单位", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        SelectionRow(supplementUnits, supplementUnit) { supplementUnit = it }
                        Text("这里只记录实际补充情况，不提供剂量建议；具体用量请遵照医生或产品说明。", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    "MILESTONE" -> {
                        val milestoneTitleInvalid = hasAttemptedSubmit && milestoneTitle.isBlank()
                        OutlinedTextField(
                            value = milestoneTitle,
                            onValueChange = { milestoneTitle = it.take(60) },
                            modifier = Modifier.fillMaxWidth(),
                            label = { Text("里程碑名称") },
                            isError = milestoneTitleInvalid,
                            supportingText = {
                                if (milestoneTitleInvalid) Text("请输入里程碑名称")
                            },
                            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                            singleLine = true
                        )
                        Text("记录宝宝第一次做到这件事的日期，也可以补充备注。", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    "TEMPERATURE" -> {
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                                Text("体温", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                val temperatureInputInvalid = isTemperatureInputInvalid(temperatureC)
                                OutlinedTextField(
                                    value = temperatureC,
                                    onValueChange = { raw -> temperatureC = raw.filter { it.isDigit() || it == '.' || it == ',' }.replace(',', '.') },
                                    modifier = Modifier.fillMaxWidth(),
                                    label = { Text("体温（℃）") },
                                    isError = temperatureInputInvalid,
                                    supportingText = {
                                        Text(
                                            if (temperatureInputInvalid) "体温请填写 30.0–45.0 ℃ 的有效数值"
                                            else "记录实际测量值，例如 36.8 ℃（范围 30.0–45.0 ℃）"
                                        )
                                    },
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Done),
                                    singleLine = true
                                )
                                Text("测量方式", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    listOf("腋温", "耳温", "额温").forEach { method ->
                                        FilterChip(selected = temperatureMethod == method, onClick = { temperatureMethod = method }, label = { Text(method) })
                                    }
                                }
                            }
                        }
                        Text("请按实际使用的测量方式记录；不同测量方式的数值不宜直接横向比较。", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    "GROWTH" -> {
                        Text(
                            "按本次实际测量填写即可，体重、身长和头围可以单独记录，不必每次都测齐。",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        if (hasAttemptedSubmit && weightKg.isBlank() && lengthCm.isBlank() && headCm.isBlank()) {
                            Text(
                                "请至少填写体重、身长或头围中的一项",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error,
                                fontWeight = FontWeight.Medium
                            )
                        }
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("体重", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                val weightInputInvalid = isOptionalMeasurementInvalid(weightKg, "体重", 0.1, 80.0)
                                OutlinedTextField(
                                    value = weightKg,
                                    onValueChange = { raw -> weightKg = raw.filter { it.isDigit() || it == '.' || it == ',' }.replace(',', '.') },
                                    modifier = Modifier.fillMaxWidth(),
                                    label = { Text("体重（kg）") },
                                    isError = weightInputInvalid,
                                    supportingText = {
                                        Text(if (weightInputInvalid) "体重需填写 0.1–80 kg 的有效数值" else "可留空；填写范围 0.1–80 kg，例如 5.8 kg")
                                    },
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Next),
                                    singleLine = true
                                )
                            }
                        }
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("身长", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                val lengthInputInvalid = isOptionalMeasurementInvalid(lengthCm, "身长", 20.0, MAX_LENGTH_HEIGHT_CM)
                                OutlinedTextField(
                                    value = lengthCm,
                                    onValueChange = { raw -> lengthCm = raw.filter { it.isDigit() || it == '.' || it == ',' }.replace(',', '.') },
                                    modifier = Modifier.fillMaxWidth(),
                                    label = { Text("身长（cm）") },
                                    isError = lengthInputInvalid,
                                    supportingText = {
                                        Text(if (lengthInputInvalid) "身长需填写 20–150 cm 的有效数值" else "可留空；填写范围 20–150 cm，例如 60.5 cm")
                                    },
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Next),
                                    singleLine = true
                                )
                            }
                        }
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.42f))
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("头围", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                                val headInputInvalid = isOptionalMeasurementInvalid(headCm, "头围", 20.0, 70.0)
                                OutlinedTextField(
                                    value = headCm,
                                    onValueChange = { raw -> headCm = raw.filter { it.isDigit() || it == '.' || it == ',' }.replace(',', '.') },
                                    modifier = Modifier.fillMaxWidth(),
                                    label = { Text("头围（cm）") },
                                    isError = headInputInvalid,
                                    supportingText = {
                                        Text(if (headInputInvalid) "头围需填写 20–70 cm 的有效数值" else "可留空；填写范围 20–70 cm，例如 39.0 cm")
                                    },
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Done),
                                    singleLine = true
                                )
                            }
                        }
                    }
                }
                OutlinedTextField(
                    value = note,
                    onValueChange = { note = it.take(120) },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("备注（可选）") },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    minLines = 1,
                    maxLines = 2
                )
            }
            fun submit(keepOpen: Boolean) {
                                hasAttemptedSubmit = true
                                val timestamp = date.atTime(hour, minute).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
                                var payload = JSONObject()
                                when (eventType) {
                                    "FEEDING" -> {
                                        payload = try {
                                            buildFeedingPayload(feedingMethod, amountText, breastMinutes).also {
                                                FeedingPreferences.saveLastSelection(context, feedingMethod, amountText, breastMinutes)
                                            }
                                        } catch (validation: IllegalArgumentException) {
                                            error = validation.message
                                            return
                                        }
                                    }
                                    "DIAPER" -> {
                                        if (isDiaperSelectionInvalid(urine, stool)) { error = "请至少选择一项护理情况"; return }
                                        payload.put("urine", urine).put("stool", stool)
                                        if (stool) payload.put("stoolShape", stoolShape).put("stoolColor", stoolColor).put("stoolAmount", stoolAmount)
                                    }
                                    "SLEEP" -> {
                                        val duration = try {
                                            parseSleepDuration(sleepMinutesText)
                                        } catch (validation: IllegalArgumentException) {
                                            error = validation.message
                                            return
                                        }
                                        payload.put("durationMinutes", duration)
                                    }
                                    "SOLID_FOOD" -> {
                                        val name = if (foodName == "其他") customFoodName.trim() else foodName
                                        if (name.isBlank()) { error = "请输入食物名称"; return }
                                        val amount = try {
                                            parseOptionalRecordAmount(foodAmount, "辅食数量", 10000.0)
                                        } catch (validation: IllegalArgumentException) {
                                            error = validation.message
                                            return
                                        }
                                        payload.put("foodName", name)
                                            .put("foodCategory", foodCategory)
                                            .put("foodStage", foodStage)
                                            .put("eatingStatus", foodStatus)
                                            .put("foodReaction", foodReaction)
                                        if (foodReaction == "出现不适" && foodReactionNote.isNotBlank()) {
                                            payload.put("foodReactionNote", foodReactionNote.trim())
                                        }
                                        if (amount != null) payload.put("amount", amount).put("unit", foodUnit)
                                    }
                                    "SUPPLEMENT" -> {
                                        val name = if (supplementName == "其他") customSupplementName.trim() else supplementName
                                        if (name.isBlank()) { error = "请输入补充项目名称"; return }
                                        val amount = try {
                                            parseOptionalRecordAmount(supplementAmount, "补充数量", 100000.0)
                                        } catch (validation: IllegalArgumentException) {
                                            error = validation.message
                                            return
                                        }
                                        payload.put("supplementName", name)
                                        if (amount != null) payload.put("amount", amount)
                                        if (supplementAmount.isNotBlank()) payload.put("unit", supplementUnit)
                                    }
                                    "MILESTONE" -> {
                                        val title = milestoneTitle.trim()
                                        if (title.isBlank()) { error = "请输入里程碑名称"; return }
                                        payload.put("milestoneTitle", title)
                                        if (milestoneId.isNotBlank()) payload.put("milestoneId", milestoneId)
                                    }
                                    "TEMPERATURE" -> {
                                        val value = try {
                                            parseTemperatureC(temperatureC)
                                        } catch (validation: IllegalArgumentException) {
                                            error = validation.message
                                            return
                                        }
                                        payload.put("temperatureC", value).put("measurementMethod", temperatureMethod)
                                    }
                                    "GROWTH" -> {
                                        val measurements = try {
                                            Triple(
                                                parseOptionalMeasurement(weightKg, "体重", 0.1, 80.0),
                                                parseOptionalMeasurement(lengthCm, "身长", 20.0, MAX_LENGTH_HEIGHT_CM),
                                                parseOptionalMeasurement(headCm, "头围", 20.0, 70.0)
                                            )
                                        } catch (validation: IllegalArgumentException) {
                                            error = validation.message
                                            return
                                        }
                                        val (weight, length, head) = measurements
                                        if (weight == null && length == null && head == null) {
                                            error = "请至少填写一项测量数据"
                                            return
                                        }
                                        weight?.let { payload.put("weightGrams", (it * 1000).toInt()) }
                                        length?.let { payload.put("lengthCm", it) }
                                        head?.let { payload.put("headCircumferenceCm", it) }
                                    }
                                }
                                when (eventType) {
                                    "DIAPER" -> RecordPreferences.save(context, mapOf(
                                        RecordPreferences.DIAPER_SHAPE to stoolShape,
                                        RecordPreferences.DIAPER_COLOR to stoolColor,
                                        RecordPreferences.DIAPER_AMOUNT to stoolAmount
                                    ), mapOf(
                                        RecordPreferences.DIAPER_URINE to urine,
                                        RecordPreferences.DIAPER_STOOL to stool
                                    ))
                                    "SLEEP" -> RecordPreferences.save(context, mapOf(RecordPreferences.SLEEP_DURATION to sleepMinutesText))
                                    "SOLID_FOOD" -> RecordPreferences.save(context, mapOf(
                                        RecordPreferences.FOOD_NAME to if (foodName == "其他") customFoodName.trim() else foodName,
                                        RecordPreferences.FOOD_UNIT to foodUnit,
                                        RecordPreferences.FOOD_CATEGORY to foodCategory,
                                        RecordPreferences.FOOD_STAGE to foodStage,
                                        RecordPreferences.FOOD_STATUS to foodStatus,
                                        RecordPreferences.FOOD_REACTION to foodReaction
                                    ))
                                    "SUPPLEMENT" -> RecordPreferences.save(context, mapOf(
                                        RecordPreferences.SUPPLEMENT_NAME to if (supplementName == "其他") customSupplementName.trim() else supplementName,
                                        RecordPreferences.SUPPLEMENT_UNIT to supplementUnit
                                    ))
                                }
                                if (note.isNotBlank()) payload.put("note", note.trim())
                                onSave(eventType, payload, timestamp, keepOpen) { saved ->
                                    if (saved && keepOpen) {
                                        // Clear record-specific values only after the local save succeeds.
                                        val nextTime = LocalDateTime.now()
                                        // Keep the selected date for batch backfilling; only refresh the time.
                                        hour = nextTime.hour
                                        minute = nextTime.minute
                                        note = ""
                                        foodAmount = ""
                                        foodReactionNote = ""
                                        supplementAmount = ""
                                        weightKg = ""
                                        lengthCm = ""
                                        headCm = ""
                                        milestoneTitle = ""
                                        error = null
                                        hasAttemptedSubmit = false
                                    } else if (!saved) {
                                        error = "保存失败，已保留本次填写内容，请检查后重试"
                                    }
                                }
                            
            }
            Surface(
                modifier = Modifier.fillMaxWidth(),
                color = MaterialTheme.colorScheme.surface,
                tonalElevation = 2.dp
            ) {
                Column {
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        if (existing == null) {
                            FilledTonalButton(
                                onClick = { submit(true) },
                                enabled = !saving,
                                modifier = Modifier.weight(1f).height(52.dp)
                            ) {
                                if (saving) {
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                                        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                                        Text("保存中…")
                                    }
                                } else {
                                    Text("保存并继续")
                                }
                            }
                        }
                        Button(
                            onClick = { submit(false) },
                            enabled = !saving,
                            modifier = Modifier.weight(1f).height(52.dp)
                        ) {
                            if (saving) {
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                                    Text("保存中…")
                                }
                            } else {
                                Text("保存记录")
                            }
                        }
                    }
                }
            }
        }
    }
    if (showEventTimePicker) DateTimeOptionDialog(
        initial = date.atTime(hour, minute), includeTime = true,
        onDismiss = { showEventTimePicker = false },
        onConfirm = { selected ->
            date = selected.toLocalDate()
            hour = selected.hour
            minute = selected.minute
            showEventTimePicker = false
        }
    )
}




internal fun isMilkAmountInputInvalid(raw: String): Boolean =
    raw.isNotBlank() && (raw.toIntOrNull()?.let { it !in 1..1000 } ?: true)

internal fun isDiaperSelectionInvalid(urine: Boolean, stool: Boolean): Boolean =
    !urine && !stool

internal fun sanitizeMilkAmountInput(raw: String): String =
    raw.filter(Char::isDigit).take(4)

internal fun adjustSleepDuration(current: Int, delta: Int): Int =
    (current.toLong() + delta.toLong()).coerceIn(10L, 720L).toInt()

internal fun adjustMilkAmount(current: Int, delta: Int, maximum: Int): Int {
    require(maximum >= 5)
    return (current.toLong() + delta.toLong()).coerceIn(5L, maximum.toLong()).toInt()
}

// Shared by the sleep-duration editor; feeding now uses dedicated press controls.
internal fun discreteSliderStepCount(min: Int, max: Int, step: Int): Int {
    require(step > 0 && max > min && (max - min) % step == 0)
    return ((max - min) / step - 1).coerceAtLeast(0)
}

internal fun snapSliderValue(value: Float, min: Int, max: Int, step: Int): Int {
    require(step > 0 && max >= min)
    val snapped = min + (((value - min) / step).roundToInt() * step)
    return snapped.coerceIn(min, max)
}

@Composable
private fun SliderRuler(value: Int, min: Int, max: Int, step: Int) {
    val tickColor = MaterialTheme.colorScheme.outlineVariant
    val activeColor = MaterialTheme.colorScheme.primary
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Canvas(Modifier.fillMaxWidth().height(12.dp)) {
            val count = ((max - min) / step).coerceAtLeast(1)
            repeat(count + 1) { index ->
                val x = size.width * index / count.toFloat()
                val major = index % 5 == 0
                drawLine(
                    color = if (min + index * step == value) activeColor else tickColor,
                    start = Offset(x, 0f),
                    end = Offset(x, if (major) size.height else size.height * 0.48f),
                    strokeWidth = if (min + index * step == value) 2.dp.toPx() else 1.dp.toPx()
                )
            }
        }
        val labels = listOf(
            (value - step * 2).coerceAtLeast(min),
            (value - step).coerceAtLeast(min),
            value.coerceIn(min, max),
            (value + step).coerceAtMost(max),
            (value + step * 2).coerceAtMost(max)
        )
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            labels.forEachIndexed { index, label ->
                Text(
                    label.toString(),
                    style = MaterialTheme.typography.labelSmall,
                    color = if (index == 2) activeColor else MaterialTheme.colorScheme.onSurfaceVariant,
                    fontWeight = if (index == 2) FontWeight.Bold else FontWeight.Normal
                )
            }
        }
    }
}

@Composable
private fun AdjustValueButton(
    symbol: String,
    description: String,
    delta: Int,
    enabled: Boolean,
    onAdjust: (Int) -> Unit,
    modifier: Modifier = Modifier
) {
    val latestOnAdjust = rememberUpdatedState(onAdjust)
    val longPressTimeout = androidx.compose.ui.platform.LocalViewConfiguration.current.longPressTimeoutMillis
    val colors = MaterialTheme.colorScheme
    Surface(
        modifier = modifier
            .height(54.dp)
            .semantics {
                role = Role.Button
                onClick {
                    if (enabled) latestOnAdjust.value(delta)
                    enabled
                }
            }
            .pointerInput(delta, enabled) {
                detectTapGestures(
                    onPress = {
                        if (enabled) {
                            coroutineScope {
                                var longPressed = false
                                val repeatJob = launch {
                                    delay(longPressTimeout)
                                    longPressed = true
                                    while (isActive) {
                                        latestOnAdjust.value(delta * 5)
                                        delay(150L)
                                    }
                                }
                                val released = tryAwaitRelease()
                                repeatJob.cancel()
                                if (released && !longPressed) {
                                    latestOnAdjust.value(delta)
                                }
                            }
                        }
                    }
                )
            },
        shape = RoundedCornerShape(14.dp),
        color = if (enabled) colors.secondaryContainer else colors.surfaceVariant.copy(alpha = 0.45f),
        contentColor = if (enabled) colors.onSecondaryContainer else colors.onSurfaceVariant.copy(alpha = 0.55f),
        tonalElevation = if (enabled) 1.dp else 0.dp
    ) {
        Row(
            modifier = Modifier.fillMaxSize(),
            horizontalArrangement = Arrangement.Center,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(symbol, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Medium)
            Spacer(Modifier.width(8.dp))
            Text(description, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
        }
    }
}
