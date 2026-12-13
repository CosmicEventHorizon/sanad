package com.sanad.host

import androidx.activity.compose.setContent
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.assertIsDisplayed
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.runtime.OtaManifest
import com.sanad.runtime.OtaStore
import java.io.File
import java.util.zip.ZipFile
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class OtaFeatureInstrumentedTest {
    @get:Rule val compose = createEmptyComposeRule()

    @Test fun missingReleaseKeepsAllFeaturesBehindSetup() {
        ActivityScenario.launch(MainActivity::class.java).use {
            compose.onNodeWithText("Preparing your app").assertIsDisplayed()
            compose.onNodeWithText("Scan a form").assertDoesNotExist()
        }
    }

    @Test fun downloadedDexResourcesNativeBridgeAndUiWorkWithoutInstallingFeatureApk() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val target = instrumentation.targetContext
        val fixture = InstrumentationRegistry.getArguments().getString("fixture_zip")
            ?: error("Provide fixture_zip containing the generated local validation fixture")
        val store = OtaStore(File(target.filesDir, "ota"))
        val release = ZipFile(fixture).use { archive ->
            val manifest = OtaManifest.parse(archive.getInputStream(archive.getEntry("fixture-manifest.json")).bufferedReader().use { it.readText() })
            manifest.files.forEach { item ->
                if (!store.complete(item)) {
                    val part = File(store.objects, item.objectName + ".part")
                    archive.getInputStream(archive.getEntry(item.objectName)).use { input -> part.outputStream().use { input.copyTo(it) } }
                    store.seal(item, part)
                }
            }
            store.activate(manifest); store.healthy(); manifest
        }
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            lateinit var host: MainActivity
            scenario.onActivity { host = it }
            // Match production: native model/package validation runs off the UI thread.
            val loaded = FeatureLoader(host, store).load(release)
            assertEquals(1, loaded.entry.apiVersion)
            assertNotEquals(host.classLoader, loaded.entry.javaClass.classLoader)
            val id = loaded.context.resources.getIdentifier("scan_form", "string", "com.sanad.app")
            assertTrue(id != 0)
            val expected = loaded.context.getString(id)
            scenario.onActivity { activity -> activity.setContent { loaded.entry.Content(loaded.context) } }
            compose.onNodeWithText(expected).assertIsDisplayed()
            compose.onNodeWithText("Preparing your app").assertDoesNotExist()
        }
    }
}
