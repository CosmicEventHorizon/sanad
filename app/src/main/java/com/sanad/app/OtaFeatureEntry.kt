package com.sanad.app

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalConfiguration
import androidx.activity.compose.LocalActivityResultRegistryOwner
import androidx.activity.compose.LocalOnBackPressedDispatcherOwner
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import androidx.lifecycle.viewmodel.compose.LocalViewModelStoreOwner
import com.sanad.app.di.AppContainer
import com.sanad.app.presentation.SanadViewModelFactory
import com.sanad.app.presentation.theme.SanadTheme
import com.sanad.runtime.FeatureEntry
import com.sanad.runtime.HOST_API
import com.sanad.runtime.OtaAssets
import com.sanad.app.infrastructure.assets.AndroidFormAssetCatalog
import org.json.JSONObject

/** The entire existing UI and pipeline live in this downloadable module. */
class OtaFeatureEntry : FeatureEntry {
    override val apiVersion = HOST_API
    override fun validate(context: Context) {
        val assets = OtaAssets(context)
        val forms = AndroidFormAssetCatalog(assets).getAvailableForms()
        require(forms.isNotEmpty()) { "No complete form bundles were downloaded" }
        val routing = assets.open("models/dayone/form_routing.json").bufferedReader().use { JSONObject(it.readText()) }
        val classes = routing.getJSONArray("classes")
        for (index in 0 until classes.length()) require(forms.any { it.formId == classes.getString(index) }) { "A required form bundle is missing" }
        fun requireFile(path: String) {
            require(assets.file(path)?.isFile == true) { "A required pipeline file is missing: $path" }
        }
        fun references(value: Any?) {
            when (value) {
                is JSONObject -> value.keys().forEach { references(value.get(it)) }
                is org.json.JSONArray -> (0 until value.length()).forEach { references(value.get(it)) }
                is String -> if (value.startsWith("forms/") || value.startsWith("models/")) {
                    if (value.substringAfterLast('/').contains('.')) requireFile(value)
                    else require(assets.list(value).isNotEmpty()) { "A required model directory is missing: $value" }
                }
            }
        }
        forms.forEach { form ->
            references(assets.open("forms/${form.formId}/spec.json").bufferedReader().use { JSONObject(it.readText()) })
        }
        val weights = assets.open("models/dayone/weights_manifest.json").bufferedReader().use { JSONObject(it.readText()).getJSONObject("files") }
        weights.keys().forEach { requireFile("models/dayone/$it") }
        listOf("models/dayone/forms.onnx", "models/dayone/script.onnx", "models/document_orientation.onnx").forEach(::requireFile)
        listOf("models/ppocrv5_latin", "models/ppocrv5_numeric", "models/ppocrv5_arabic", "models/ppocrv5_arabic_handwriting", "models/ppocrv5_arabic_numeric").forEach { directory ->
            listOf("recognizer.onnx", "ppocrv6_dict.txt", "input_configuration.json").forEach { requireFile("$directory/$it") }
        }
        requireFile("models/ppocrv5_latin/character_prior.json")
        require(context.getString(R.string.app_name).isNotBlank()) { "Feature resources could not be loaded" }
        // Exercise the same native inference bridge used by scanning before unlocking.
        val env = ai.onnxruntime.OrtEnvironment.getEnvironment()
        com.sanad.app.infrastructure.ocr.AssetOnnxSessionLoader(context, env).load("models/dayone/forms.onnx").use { }
    }
    @Composable
    override fun Content(context: Context) {
        val activityResults=checkNotNull(LocalActivityResultRegistryOwner.current)
        val backDispatcher=checkNotNull(LocalOnBackPressedDispatcherOwner.current)
        val owner = remember(context) { object : ViewModelStoreOwner { override val viewModelStore = ViewModelStore() } }
        DisposableEffect(owner) { onDispose { owner.viewModelStore.clear() } }
        val container = remember(context) { AppContainer(context) }
        DisposableEffect(container) { onDispose { container.close() } }
        val factory = remember(container) { SanadViewModelFactory(container) }
        CompositionLocalProvider(LocalContext provides context, LocalConfiguration provides context.resources.configuration,
            LocalViewModelStoreOwner provides owner,LocalActivityResultRegistryOwner provides activityResults,
            LocalOnBackPressedDispatcherOwner provides backDispatcher) {
            SanadTheme { SanadNavigation(factory) }
        }
    }
}
