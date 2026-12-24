package com.sanad.app.presentation.components
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import com.sanad.runtime.OtaAssets
import org.json.JSONObject

data class FieldPresentation(val label: String, val hint: String, val captureSupported: Boolean)

@Composable
fun formFieldPresentation(formType: String): Map<String,FieldPresentation> {
    val context=LocalContext.current
    val french=androidx.compose.ui.platform.LocalConfiguration.current.locales[0].language=="fr"
    return remember(context,formType,french) {
        runCatching {
            val sections=OtaAssets(context).open("forms/$formType/template.json").bufferedReader().use { JSONObject(it.readText()) }.getJSONArray("sections")
            buildMap {
                for(section in 0 until sections.length()) {
                    val fields=sections.getJSONObject(section).getJSONArray("fields")
                    for(index in 0 until fields.length()) {
                        val field=fields.getJSONObject(index);val key=field.getString("id")
                        put(key,FieldPresentation(readableFieldLabel(key,field.optString(if(french)"label" else "label_en",field.optString("label",key))),
                            field.optString(if(french)"input_hint" else "input_hint_en",""),field.optBoolean("capture_supported",true)))
                    }
                }
            }
        }.getOrDefault(emptyMap())
    }
}

fun readableFieldLabel(key: String, label: String = key): String =
    (if(label==key)key.substringAfterLast('.') else label).replace('_',' ').replaceFirstChar { it.uppercase() }

@Composable
fun formFieldLabels(formType: String): Map<String,String> {
    val presentation=formFieldPresentation(formType)
    return remember(presentation) { presentation.mapValues { it.value.label } }
}
