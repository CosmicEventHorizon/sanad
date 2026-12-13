package com.sanad.app

import android.os.Bundle
import androidx.test.runner.AndroidJUnitRunner
import com.sanad.runtime.OtaManifest
import com.sanad.runtime.OtaStore
import java.io.File
import java.util.zip.ZipFile

/** Test-only seeding uses the SAME object verification/storage as production OTA. */
class OtaTestRunner : AndroidJUnitRunner() {
    private var fixture: String? = null
    override fun onCreate(arguments: Bundle) {
        fixture = arguments.getString("fixture_zip")
        super.onCreate(arguments)
    }
    override fun onStart() {
        val store = OtaStore(File(targetContext.filesDir, "ota"))
        fixture?.let { path ->
            ZipFile(path).use { archive ->
                val manifest = OtaManifest.parse(archive.getInputStream(archive.getEntry("fixture-manifest.json")).bufferedReader().use { it.readText() })
                manifest.files.forEach { item ->
                    if (!store.complete(item)) {
                        val part = File(store.objects, item.objectName + ".part")
                        archive.getInputStream(archive.getEntry(item.objectName)).use { input -> part.outputStream().use { input.copyTo(it) } }
                        store.seal(item, part)
                    }
                }
                store.activate(manifest); store.healthy()
            }
        }
        check(store.active() != null) { "Seed downloaded models with -e fixture_zip /data/local/tmp/sanad-full-fixture.zip (ota/make_device_fixture.py --full)" }
        super.onStart()
    }
}
