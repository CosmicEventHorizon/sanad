package com.sanad.host

import androidx.activity.compose.setContent
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.*
import androidx.compose.runtime.*
import androidx.compose.foundation.layout.Box
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.runtime.OtaManifest
import com.sanad.runtime.OtaStore
import java.io.File
import java.util.zip.ZipFile
import org.junit.Assert.*
import org.junit.Before
import org.junit.After
import org.junit.Rule
import androidx.test.rule.GrantPermissionRule
import kotlinx.coroutines.awaitCancellation
import com.sanad.runtime.UpdateProgress
import android.content.Intent
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class OtaFeatureInstrumentedTest {
    @get:Rule val permissions = GrantPermissionRule.grant(android.Manifest.permission.POST_NOTIFICATIONS)
    @get:Rule val compose = createEmptyComposeRule()
    // Kotlin's internal accessor suffix differs between the installed release
    // host and the debug instrumentation APK. Resolve these test hooks by name.
    @Suppress("UNCHECKED_CAST")
    private fun idleDownloads() {
        val getter=OtaDownloads.javaClass.methods.single { it.name.startsWith("getMutable") }
        (getter.invoke(OtaDownloads) as kotlinx.coroutines.flow.MutableStateFlow<DownloadState>).value=DownloadState.Idle
    }
    private fun setPreparer(value: suspend (OtaStore,(UpdateProgress)->Unit)->OtaManifest) {
        val companion=OtaDownloadService.Companion
        companion.javaClass.methods.single { it.name.startsWith("setPreparer") }.invoke(companion,value)
    }
    @Suppress("UNCHECKED_CAST")
    private fun restorePreparer() {
        val companion=OtaDownloadService.Companion
        val original=companion.javaClass.methods.single { it.name.startsWith("getProductionPreparer") }.invoke(companion)
        setPreparer(original as suspend (OtaStore,(UpdateProgress)->Unit)->OtaManifest)
    }
    @Before fun holdDownloadsDuringUiTests() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        context.getSharedPreferences("ota_download", 0).edit().putBoolean("paused", false).apply()
        idleDownloads()
        setPreparer { _, callback ->
            callback(UpdateProgress("Checking for updates…"))
            awaitCancellation()
        }
    }
    @After fun stopTestDownloader() {
        InstrumentationRegistry.getInstrumentation().targetContext.stopService(Intent(InstrumentationRegistry.getInstrumentation().targetContext, OtaDownloadService::class.java))
        InstrumentationRegistry.getInstrumentation().waitForIdleSync()
        restorePreparer()
        idleDownloads()
    }

    @Test fun missingReleaseKeepsAllFeaturesBehindSetup() {
        ActivityScenario.launch(MainActivity::class.java).use {
            compose.onNodeWithText("Preparing your app").assertIsDisplayed()
            compose.onNodeWithText("Scan a form").assertDoesNotExist()
        }
    }

    @Test fun candidateDay1BrandRendersThroughTheInstalledHost() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val host=instrumentation.targetContext
        val args=InstrumentationRegistry.getArguments()
        val (context,store)=CandidateOtaValidation.prepare(host,
            checkNotNull(args.getString("candidate")),checkNotNull(args.getString("certificate_sha256")))
        val loaded=FeatureLoader(context,store).load(checkNotNull(store.active()))
        if(args.getString("redesign")=="true") {
            val scans=File(host.filesDir,"scans")
            scans.walkTopDown().filter { it.isFile }.forEach { original->
                val copy=File(context.filesDir,"scans/"+original.relativeTo(scans).invariantSeparatorsPath)
                copy.parentFile!!.mkdirs();original.copyTo(copy,overwrite=true)
            }
        }
        if(args.getString("value_only_review")=="true") {
            val field=loaded.context.classLoader.loadClass("com.sanad.app.domain.model.RecognizedField")
            val constructor=field.getConstructor(String::class.java,String::class.java,Float::class.javaPrimitiveType)
            val policy=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.FieldReviewPolicy")
            val instance=policy.getField("INSTANCE").get(null)
            val evaluate=policy.getMethod("flaggedKeys",String::class.java,List::class.java)
            val plausible=listOf(constructor.newInstance("patient_name","Amina",0f),
                constructor.newInstance("birth_weight_g","3200",.01f),
                constructor.newInstance("delivery_date","2026-12-25",.1f),
                constructor.newInstance("instruments_forceps","false",.1f))
            assertTrue((evaluate.invoke(instance,"Delivery",plausible) as Set<*>).isEmpty())
            val impossible=listOf(constructor.newInstance("birth_weight_g","99999999",.99f),
                constructor.newInstance("delivery_date","31/02/2026",.99f),
                constructor.newInstance("patient_name","",0f))
            assertEquals(setOf("birth_weight_g","delivery_date"),evaluate.invoke(instance,"Delivery",impossible))
            instrumentation.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_VALUE_ONLY_REVIEW=passed\n") })
            store.healthy()
            return
        }
        val artwork=loaded.context.resources.getIdentifier("day1_mark","drawable","com.sanad.app")
        assertTrue("Downloaded feature must resolve its Day1 artwork",artwork!=0)
        ActivityScenario.launch(MainActivity::class.java).use { scenario->
            scenario.onActivity { activity->
                activity.setShowWhenLocked(true)
                activity.setTurnScreenOn(true)
                activity.window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                activity.setContent { loaded.entry.Content(loaded.context) }
            }
            compose.onNodeWithContentDescription("Day1").assertIsDisplayed()
            if(args.getString("redesign")=="true") {
                fun capture(name:String) {
                    val path=File(host.getExternalFilesDir(null),"ui-redesign-$name.png")
                    path.outputStream().use { compose.onRoot().captureToImage().asAndroidBitmap().compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) }
                }
                fun prefix(tag:String)=SemanticsMatcher("tag prefix $tag") {
                    it.config.contains(SemanticsProperties.TestTag) && it.config[SemanticsProperties.TestTag].startsWith(tag) &&
                        it.config[SemanticsProperties.TestTag]!="saved-patient-search"
                }
                compose.onNodeWithTag("patient-entry-date_of_birth.day").performScrollTo().assertExists()
                compose.onNodeWithTag("patient-entry-date_of_birth.month").assertExists()
                compose.onNodeWithTag("patient-entry-date_of_birth.year").assertExists()
                capture("entry")
                compose.onNodeWithTag("saved-patients").performClick()
                compose.waitUntil(10000) { compose.onAllNodes(prefix("saved-patient-")).fetchSemanticsNodes().isNotEmpty() }
                compose.onAllNodes(prefix("saved-patient-")).onFirst().performClick()
                compose.waitUntil(10000) { compose.onAllNodesWithTag("patient-folder-RecordDetails").fetchSemanticsNodes().isNotEmpty() }
                compose.onNodeWithTag("patient-scan").assertIsDisplayed()
                compose.onNodeWithTag("patient-upload").assertIsDisplayed()
                compose.onNodeWithTag("patient-folder-RecordDetails").performClick()
                capture("dossier")
                compose.waitUntil(10000) { compose.onAllNodes(prefix("patient-form-")).fetchSemanticsNodes().isNotEmpty() }
                compose.onAllNodes(prefix("patient-form-")).onFirst().performClick()
                compose.waitUntil(10000) { compose.onAllNodesWithTag("saved-scan-0").fetchSemanticsNodes().isNotEmpty() }
                capture("record")
                compose.onNodeWithTag("review-group-identification").performScrollTo().performClick()
                capture("fields")
                compose.onNodeWithTag("collapse-all").performScrollTo().performClick()
                compose.onNodeWithTag("saved-scan-0").performScrollTo().performClick()
                compose.waitUntil(10000) { compose.onAllNodesWithTag("scan-image-viewport").fetchSemanticsNodes().isNotEmpty() }
                compose.onNodeWithTag("scan-image-viewport").performTouchInput {
                    pinch(Offset(centerX-40,centerY),Offset(centerX-140,centerY),Offset(centerX+40,centerY),Offset(centerX+140,centerY),500)
                }
                assertNotEquals("Zoom 100%",compose.onNodeWithTag("scan-image-viewport").fetchSemanticsNode().config[SemanticsProperties.StateDescription])
                compose.onNodeWithTag("scan-image-close").performClick()
                instrumentation.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_REDESIGN=passed\n") })
            }
            if(args.getString("post_read_parsing")=="true") {
                val parser=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.PostReadParser")
                val instance=parser.getField("INSTANCE").get(null)
                val normalize=parser.getMethod("normalize",String::class.java,String::class.java,String::class.java)
                assertEquals("2600",normalize.invoke(instance,"NeonateEarlyPN","weight_g","2.6 kg"))
                assertEquals("24/05",normalize.invoke(instance,"NeonateEarlyPN","consultation_date","24/05"))
                val root="patient-entry-date_of_birth"
                fun component(part:String)=compose.onNodeWithTag("$root.$part")
                fun error(part:String)=component(part).fetchSemanticsNode().config.contains(SemanticsProperties.Error)
                component("day").performScrollTo().performTextInput("24")
                component("month").performScrollTo().performTextInput("05")
                assertFalse(error("day"));assertFalse(error("month"));assertTrue(error("year"))
                component("year").performScrollTo().performTextInput("2026")
                assertFalse(error("day"));assertFalse(error("month"));assertFalse(error("year"))
                component("year").performTextClearance()
                assertFalse(error("day"));assertFalse(error("month"));assertTrue(error("year"))
                instrumentation.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_POST_READ_PARSING=passed\n") })
            }
            val screenshot=File(host.getExternalFilesDir(null),"day1-brand.png")
            compose.onRoot().captureToImage().asAndroidBitmap().let { bitmap->
                screenshot.outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) }
            }
            instrumentation.sendStatus(0,android.os.Bundle().apply {
                putString("stream","SANAD_BRAND_SCREENSHOT="+screenshot.absolutePath+"\n")
            })
            store.healthy()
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
            val homeString = InstrumentationRegistry.getArguments().getString("expected_home_string") ?: "scan_form"
            val id = loaded.context.resources.getIdentifier(homeString, "string", "com.sanad.app")
            assertTrue(id != 0)
            val expected = loaded.context.getString(id)
            InstrumentationRegistry.getArguments().getString("expected_feature_string")?.let { name ->
                val extra = loaded.context.resources.getIdentifier(name, "string", "com.sanad.app")
                assertTrue("New feature string must resolve through the old host: $name", extra != 0)
                assertTrue(loaded.context.getString(extra).isNotBlank())
            }
            scenario.onActivity { activity -> activity.setContent { loaded.entry.Content(loaded.context) } }
            compose.onNodeWithText(expected).assertIsDisplayed()
            compose.onNodeWithText("Preparing your app").assertDoesNotExist()
        }
    }

    /** Exercise the photo interaction through the existing installed host and feature Context. */
    @OptIn(InternalComposeApi::class)
    @Test fun downloadedSavedPhotoOpensAndPinchesInTheExistingAppWindow() {
        val target=InstrumentationRegistry.getInstrumentation().targetContext
        val fixture=checkNotNull(InstrumentationRegistry.getArguments().getString("fixture_zip"))
        val store=OtaStore(File(target.filesDir,"ota"))
        val release=ZipFile(fixture).use { archive ->
            val manifest=OtaManifest.parse(archive.getInputStream(archive.getEntry("fixture-manifest.json")).bufferedReader().use { it.readText() })
            manifest.files.forEach { item -> if(!store.complete(item)) {
                val part=File(store.objects,item.objectName+".part")
                archive.getInputStream(archive.getEntry(item.objectName)).use { input -> part.outputStream().use { input.copyTo(it) } }
                store.seal(item,part)
            } }
            store.activate(manifest);store.healthy();manifest
        }
        val reference="scans/ota-viewer-test/page.jpg"
        val file=File(target.filesDir,reference).apply { parentFile!!.mkdirs() }
        val bitmap=android.graphics.Bitmap.createBitmap(1800,2400,android.graphics.Bitmap.Config.ARGB_8888)
        bitmap.eraseColor(android.graphics.Color.WHITE)
        val paint=android.graphics.Paint().apply { color=android.graphics.Color.BLUE;strokeWidth=10f }
        val canvas=android.graphics.Canvas(bitmap)
        for(y in 40..2350 step 80)canvas.drawLine(0f,y.toFloat(),1800f,(y+40).toFloat(),paint)
        file.outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG,95,it) };bitmap.recycle()
        try {
            ActivityScenario.launch(MainActivity::class.java).use { scenario ->
                lateinit var host:MainActivity;scenario.onActivity { host=it }
                val loaded=FeatureLoader(host,store).load(release)
                val loader=loaded.entry.javaClass.classLoader!!
                val section=loader.loadClass("com.sanad.app.presentation.records.RecordImagesSectionKt").methods.single { it.name=="RecordImagesSection" }
                val viewer=runCatching { loader.loadClass("com.sanad.app.presentation.records.RecordImageViewerKt").methods.single { it.name=="RecordImageViewer" } }.getOrNull()
                val description=loaded.context.getString(loaded.context.resources.getIdentifier("scanned_images","string","com.sanad.app"))
                scenario.onActivity { activity -> activity.setContent {
                    CompositionLocalProvider(LocalContext provides loaded.context) {
                        var opened by remember { mutableStateOf<String?>(null) }
                        val composer=currentComposer
                        Box {
                            if(section.parameterCount==3)section.invoke(null,listOf(reference),composer,0)
                            else {
                                section.invoke(null,listOf(reference),{ selected:String -> opened=selected },composer,0)
                                opened?.let { selected -> checkNotNull(viewer).invoke(null,selected,{ opened=null },composer,0) }
                            }
                        }
                    }
                } }
                compose.waitUntil(20000) { compose.onAllNodesWithContentDescription(description).fetchSemanticsNodes().isNotEmpty() }
                compose.onNodeWithContentDescription(description).performClick()
                compose.waitUntil(20000) { compose.onAllNodesWithTag("scan-image-viewport").fetchSemanticsNodes().isNotEmpty() }
                compose.onNodeWithTag("scan-image-viewer").assertIsDisplayed()
                compose.onNodeWithTag("scan-image-viewport").performTouchInput {
                    pinch(Offset(centerX-40,centerY),Offset(centerX-140,centerY),Offset(centerX+40,centerY),Offset(centerX+140,centerY),500)
                }
                val zoom=compose.onNodeWithTag("scan-image-viewport").fetchSemanticsNode().config[SemanticsProperties.StateDescription]
                assertNotEquals("Zoom 100%",zoom)
                val screenshot=File(target.getExternalFilesDir("validation"),"saved-photo-zoomed.png")
                screenshot.outputStream().use { compose.onNodeWithTag("scan-image-viewer").captureToImage().asAndroidBitmap().compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) }
                compose.onNodeWithTag("scan-image-close").performClick()
                compose.onNodeWithTag("scan-image-viewer").assertDoesNotExist()
            }
        } finally { file.delete();file.parentFile?.delete() }
    }
}
