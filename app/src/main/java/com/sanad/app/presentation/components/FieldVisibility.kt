package com.sanad.app.presentation.components

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned

/** Expanding a parent does not review its offscreen descendants. */
fun Modifier.fieldSeen(key:String,enabled:Boolean,onSeen:(String)->Unit):Modifier = composed {
    var delivered by remember(key,enabled) { mutableStateOf(false) }
    onGloballyPositioned { coordinates ->
        if(enabled && !delivered && coordinates.isAttached && coordinates.size.height>0) {
            val visible=coordinates.boundsInWindow()
            if(visible.width>0 && visible.height>=coordinates.size.height*.75f) {
                delivered=true;onSeen(key)
            }
        }
    }
}
