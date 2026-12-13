package com.sanad.app.presentation.components

import com.sanad.runtime.OtaAssets
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import org.json.JSONObject

/** Resolve the same form bundle used by detection without hardcoded field lists. */
@Composable
fun formFieldLabels(formType: String): Map<String, String> {
    val context = LocalContext.current
    return remember(context, formType) {
        if (!Regex("[a-z][a-z0-9_]*").matches(formType)) return@remember emptyMap()
        runCatching {
            val template = OtaAssets(context).open("forms/$formType/template.json").bufferedReader().use { JSONObject(it.readText()) }
            buildMap {
                val sections = template.getJSONArray("sections")
                for (i in 0 until sections.length()) {
                    val fields = sections.getJSONObject(i).getJSONArray("fields")
                    for (j in 0 until fields.length()) {
                        val field = fields.getJSONObject(j)
                        val key = field.getString("id")
                        val id = context.resources.getIdentifier(field.getString("label_string_resource"), "string", context.packageName)
                        put(key, if (id == 0) key else context.getString(id))
                    }
                }
            }
        }.getOrDefault(emptyMap())
    }
}
