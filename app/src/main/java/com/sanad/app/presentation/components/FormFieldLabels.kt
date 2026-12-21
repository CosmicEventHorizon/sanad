package com.sanad.app.presentation.components
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import com.sanad.runtime.OtaAssets
import org.json.JSONObject
@Composable
fun formFieldLabels(formType: String): Map<String,String> {
    val context=LocalContext.current
    return remember(context,formType) {
        runCatching {
            val fields=OtaAssets(context).open("forms/$formType/template.json").bufferedReader().use { JSONObject(it.readText()) }.getJSONArray("sections").getJSONObject(0).getJSONArray("fields")
            (0 until fields.length()).associate { i -> val f=fields.getJSONObject(i);val k=f.getString("id");k to f.optString("label",k).replace('_',' ') }
        }.getOrDefault(emptyMap())
    }
}
