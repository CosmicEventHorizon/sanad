package com.sanad.app.presentation.components
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import com.sanad.runtime.OtaAssets
import org.json.JSONObject

data class FieldPresentation(val label: String)

@Composable
fun formFieldPresentation(formType: String): Map<String,FieldPresentation> {
    val context=LocalContext.current
    val french=currentUiLocale().language=="fr"
    return remember(context,formType,french) {
        runCatching {
            val sections=OtaAssets(context).open("forms/$formType/template.json").bufferedReader().use { JSONObject(it.readText()) }.getJSONArray("sections")
            buildMap {
                for(section in 0 until sections.length()) {
                    val fields=sections.getJSONObject(section).getJSONArray("fields")
                    for(index in 0 until fields.length()) {
                        val field=fields.getJSONObject(index);val key=field.getString("id")
                        put(key,FieldPresentation(readableFieldLabel(key,field.optString(if(french)"label" else "label_en",field.optString("label",key)))))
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
