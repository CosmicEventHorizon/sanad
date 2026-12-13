package com.sanad.host

import android.content.Context
import android.content.ContextWrapper
import android.content.res.Resources
import android.view.LayoutInflater
import com.sanad.runtime.FeatureEntry
import com.sanad.runtime.FEATURE_ENTRY
import com.sanad.runtime.HOST_API
import com.sanad.runtime.OtaManifest
import com.sanad.runtime.OtaStore
import dalvik.system.DexClassLoader
import java.io.File

/** Dependencies resolve in the host; only feature classes/resources come from Drive. */
class FeatureLoader(private val host: Context, private val store: OtaStore) {
    data class Loaded(val entry: FeatureEntry, val context: Context, val release: String)
    fun load(manifest: OtaManifest): Loaded {
        val apk = store.file(manifest.module)
        require(store.verify(manifest.module, apk)) { "Feature checksum failed" }
        check(apk.setReadOnly()) // Required for dynamic code on Android 14+.
        val loader = DexClassLoader(apk.absolutePath, File(host.codeCacheDir, "feature-dex").apply { mkdirs() }.absolutePath,
            host.applicationInfo.nativeLibraryDir, host.classLoader)
        val info = host.packageManager.getPackageArchiveInfo(apk.absolutePath, 0)?.applicationInfo
            ?: error("The feature package is invalid")
        info.sourceDir = apk.absolutePath
        info.publicSourceDir = apk.absolutePath
        val resources = host.packageManager.getResourcesForApplication(info)
        val context = object : ContextWrapper(host) {
            override fun getResources(): Resources = resources
            override fun getAssets() = resources.assets
            override fun getClassLoader(): ClassLoader = loader
            override fun getApplicationContext(): Context = this
            override fun getTheme(): Resources.Theme = resources.newTheme().apply {
                val id = resources.getIdentifier("Theme.Sanad", "style", "com.sanad.app")
                if (id != 0) applyStyle(id, true)
            }
            override fun getSystemService(name: String): Any? = if (name == Context.LAYOUT_INFLATER_SERVICE)
                LayoutInflater.from(host).cloneInContext(this) else super.getSystemService(name)
        }
        val entry = loader.loadClass(FEATURE_ENTRY).getDeclaredConstructor().newInstance() as FeatureEntry
        require(entry.apiVersion == HOST_API) { "Feature and host API do not match" }
        entry.validate(context)
        return Loaded(entry, context, manifest.release)
    }
}
