package com.sanad.runtime

import android.content.Context
import java.io.File
import java.io.InputStream

/** One resolver for every pipeline asset, including JSON, dictionaries and templates. */
class OtaAssets(private val context: Context) {
    private val store = OtaStore(File(context.filesDir, "ota"))
    private val manifest by lazy { store.active() }
    fun file(path: String): File? {
        require(OtaManifest.safePath(path))
        val item = manifest?.files?.firstOrNull { it.path == path } ?: return null
        return store.file(item).takeIf { store.complete(item) }
    }
    fun open(path: String): InputStream = file(path)?.inputStream()
        ?: error("Required OTA file is missing: $path")
    fun list(path: String): Array<String> {
        val active = manifest ?: return emptyArray()
        return active.files.asSequence().filter { it.path.startsWith("$path/") }
            .map { it.path.removePrefix("$path/").substringBefore('/') }.distinct().toList().toTypedArray()
    }
}
