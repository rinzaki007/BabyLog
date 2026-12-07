package com.rinzaki.babylog

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class RecordEditorStateTest {
    @Test
    fun editorStartsClosedAndIdle() {
        val state = RecordEditorState()

        assertNull(state.addingEvent)
        assertFalse(state.showRecordTypePicker)
        assertNull(state.editingEvent)
        assertFalse(state.savingEvent)
    }

    @Test
    fun editorStateCanRepresentPickerNewEditAndSavingTransitions() {
        val state = RecordEditorState()

        state.showRecordTypePicker = true
        assertEquals(true, state.showRecordTypePicker)

        state.showRecordTypePicker = false
        state.addingEvent = "FEEDING"
        assertEquals("FEEDING", state.addingEvent)

        state.addingEvent = null
        state.editingEvent = null
        state.savingEvent = true
        assertNull(state.addingEvent)
        assertNull(state.editingEvent)
        assertEquals(true, state.savingEvent)

        state.savingEvent = false
        assertEquals(false, state.savingEvent)
    }
}
