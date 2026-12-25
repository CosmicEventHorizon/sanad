package com.sanad.host

import android.app.Activity
import android.app.Instrumentation
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import androidx.activity.compose.setContent
import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.core.os.LocaleListCompat
import androidx.test.core.app.ActivityScenario
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import com.sanad.runtime.OtaStore
import kotlinx.coroutines.awaitCancellation
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import java.io.File
import kotlinx.coroutines.runBlocking
import kotlin.coroutines.suspendCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.intrinsics.COROUTINE_SUSPENDED

/** Real downloaded code in the installed host, with private test DB/preferences.
 * The candidate channel uses a loopback Supabase configuration, so synthetic
 * patients cannot be uploaded to the real backend.
 */
class CandidateFeatureUiInstrumentedTest {
    @get:Rule val permissions = GrantPermissionRule.grant(
        android.Manifest.permission.CAMERA, android.Manifest.permission.POST_NOTIFICATIONS)
    @get:Rule val compose = createEmptyComposeRule()
    private val instrumentation get() = InstrumentationRegistry.getInstrumentation()
    private val host get() = instrumentation.targetContext
    private lateinit var originalLocales: LocaleListCompat

    @Before fun isolateDownloader() {
        originalLocales = AppCompatDelegate.getApplicationLocales()
        host.getSharedPreferences("ota_download",0).edit().putBoolean("paused",false).apply()
        setDownloadState(DownloadState.Idle)
        val hold: suspend (OtaStore,(com.sanad.runtime.UpdateProgress)->Unit)->com.sanad.runtime.OtaManifest =
            { _, _ -> awaitCancellation() }
        OtaDownloadService.Companion.javaClass.methods.single { it.name.startsWith("setPreparer") }
            .invoke(OtaDownloadService.Companion, hold)
    }
    @Suppress("UNCHECKED_CAST")
    private fun setDownloadState(value: DownloadState) {
        (OtaDownloads.javaClass.methods.single { it.name.startsWith("getMutable") }.invoke(OtaDownloads)
            as kotlinx.coroutines.flow.MutableStateFlow<DownloadState>).value=value
    }
    @After fun restoreDownloaderAndLocale() {
        host.stopService(Intent(host,OtaDownloadService::class.java))
        instrumentation.runOnMainSync { AppCompatDelegate.setApplicationLocales(originalLocales) }
        val companion=OtaDownloadService.Companion
        val original=companion.javaClass.methods.single { it.name.startsWith("getProductionPreparer") }.invoke(companion)
        companion.javaClass.methods.single { it.name.startsWith("setPreparer") }.invoke(companion,original)
        setDownloadState(DownloadState.Idle)
    }

    private inner class Session(val scenario: ActivityScenario<MainActivity>,val context: Context,val store: OtaStore) {
        lateinit var loaded: FeatureLoader.Loaded
        fun attach() {
            lateinit var activity: MainActivity
            scenario.onActivity { activity=it; it.setShowWhenLocked(true);it.setTurnScreenOn(true)
                it.window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
            val featureHost=object:ContextWrapper(activity) {
                override fun getFilesDir()=context.filesDir
                override fun getCacheDir()=context.cacheDir
                override fun getCodeCacheDir()=context.codeCacheDir
                override fun getDatabasePath(name:String)=context.getDatabasePath(name)
                override fun getSharedPreferences(name:String,mode:Int)=context.getSharedPreferences(name,mode)
                override fun getApplicationContext():Context=this
            }
            loaded=FeatureLoader(featureHost,store).load(checkNotNull(store.active()))
            scenario.onActivity { it.setContent { loaded.entry.Content(loaded.context) } }
            waitFor("patient-begin")
        }
        fun back() {
            instrumentation.sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_BACK)
            compose.waitForIdle()
        }
        fun enter(cin:String="UI2-TEST") {
            compose.onNodeWithTag("patient-entry-cin").performTextReplacement(cin)
            compose.onNodeWithTag("patient-entry-first_name").performTextReplacement("Amina")
            compose.onNodeWithTag("patient-entry-last_name").performTextReplacement("Test")
            compose.onNodeWithTag("patient-begin").performClick()
            waitFor("patient-scan")
        }
        fun title(form:String):String {
            val type=loaded.context.classLoader.loadClass("com.sanad.app.presentation.components.FrenchFormTitles")
            return type.getMethod("forForm",String::class.java).invoke(type.getField("INSTANCE").get(null),form) as String
        }
    }
    private fun waitFor(tag:String,timeout:Long=15000) {
        try {
            compose.waitUntil(timeout) {
                try { compose.onAllNodesWithTag(tag).fetchSemanticsNodes().isNotEmpty() }
                catch (_: IllegalStateException) { false } // Window can still be attaching/recreating.
            }
        } catch (error: androidx.compose.ui.test.ComposeTimeoutException) {
            throw AssertionError("Timed out waiting for $tag\n"+runCatching {
                compose.onAllNodes(isRoot()).onLast().printToString(maxDepth=6)
            }.getOrDefault("No attached window"),error)
        }
    }
    private fun withFeature(block: Session.()->Unit) {
        val args=InstrumentationRegistry.getArguments()
        val (context,store)=CandidateOtaValidation.prepare(host,checkNotNull(args.getString("candidate")),
            checkNotNull(args.getString("certificate_sha256")),isolatedData=true)
        val config=com.sanad.runtime.OtaAssets(context).file("models/supabase.json")!!.readText()
        require(org.json.JSONObject(config).getString("url").startsWith("https://127.0.0.1:")) {
            "Synthetic UI tests require an isolated loopback backend"
        }
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            Session(scenario,context,store).apply { attach();block() }
        }
        store.healthy()
    }
    private fun error(tag:String)=compose.onNodeWithTag(tag).fetchSemanticsNode().config.contains(SemanticsProperties.Error)
    private fun call(target:Any,name:String,vararg args:Any):Any? = runBlocking {
        suspendCoroutine { continuation ->
            try {
                val method=target.javaClass.methods.single { it.name==name && it.parameterCount==args.size+1 }
                val result=method.invoke(target,*args,continuation)
                if(result!==COROUTINE_SUSPENDED)continuation.resume(result)
            } catch(error:Throwable) { continuation.resumeWithException(error.cause ?: error) }
        }
    }
    private fun galleryFilter()=IntentFilter(Intent.ACTION_GET_CONTENT).apply {
        addCategory(Intent.CATEGORY_OPENABLE);addDataType("image/*")
    }

    @Test fun languageMenuResolvesBothDownloadedFeatureStrings() = withFeature {
        compose.onNodeWithTag("language-menu").performClick()
        compose.onNodeWithTag("language-en").assertIsDisplayed()
        compose.onNodeWithTag("language-fr").assertIsDisplayed()
    }
    @Test fun languageMenuCanOpenAndDismissRepeatedly() = withFeature {
        repeat(5) {
            compose.onNodeWithTag("language-menu").performClick()
            compose.onNodeWithTag("language-fr").assertIsDisplayed()
            back()
            compose.onNodeWithTag("language-fr").assertDoesNotExist()
            compose.onNodeWithTag("patient-begin").assertIsDisplayed()
        }
    }
    @Test fun dismissingLanguageMenuPreservesPatientEntry() = withFeature {
        compose.onNodeWithTag("patient-entry-cin").performTextInput("ENTRY-123")
        compose.onNodeWithTag("language-menu").performClick();back()
        compose.onNodeWithTag("patient-entry-cin").assertTextContains("ENTRY-123")
    }
    @Test fun frenchAndEnglishSelectionSurviveActivityRecreation() = withFeature {
        for(code in listOf("fr","en")) {
            compose.onNodeWithTag("language-menu").performClick()
            compose.onNodeWithTag("language-$code").performClick()
            compose.waitUntil(10000) { AppCompatDelegate.getApplicationLocales().get(0)?.language==code }
            // The test holds the production downloader. Reattach the candidate
            // after locale recreation rather than allowing the old public feature.
            instrumentation.waitForIdleSync();attach()
            compose.onNodeWithTag("language-menu").assertTextContains(code.uppercase(),substring=true)
            compose.onNodeWithTag("language-menu").performClick()
            compose.onNodeWithTag("language-$code").assertIsDisplayed();back()
        }
    }
    @Test fun missingCinBlocksPatientCreation() = withFeature {
        compose.onNodeWithTag("patient-begin").performClick()
        compose.onNodeWithTag("patient-entry-error").assertIsDisplayed()
        compose.onNodeWithTag("patient-scan").assertDoesNotExist()
    }
    @Test fun activityCanRecreateRepeatedlyWithoutClosingActiveRoomCollectors() = withFeature {
        repeat(4) {
            scenario.recreate();attach()
            compose.onNodeWithTag("language-menu").performClick()
            compose.onNodeWithTag("language-en").assertIsDisplayed();back()
        }
    }
    @Test fun partialDateFlagsOnlyMissingComponent() = withFeature {
        compose.onNodeWithTag("patient-entry-date_of_birth.day").performScrollTo().performTextInput("24")
        compose.onNodeWithTag("patient-entry-date_of_birth.month").performTextInput("05")
        assertFalse(error("patient-entry-date_of_birth.day"));assertFalse(error("patient-entry-date_of_birth.month"))
        assertTrue(error("patient-entry-date_of_birth.year"))
        compose.onNodeWithTag("patient-entry-date_of_birth.year").performTextInput("1995")
        assertFalse(error("patient-entry-date_of_birth.year"))
    }
    @Test fun newPatientHasEightFoldersAndOnlyDossierHasScanActions() = withFeature {
        compose.onNodeWithTag("patient-scan").assertDoesNotExist()
        compose.onNodeWithTag("patient-upload").assertDoesNotExist()
        enter()
        for(form in forms.keys) {
            compose.onNode(hasScrollToIndexAction()).performScrollToNode(hasTestTag("patient-folder-$form"))
            compose.onNodeWithTag("patient-folder-$form").assertExists()
        }
        compose.onNodeWithTag("patient-scan").assertIsDisplayed()
        compose.onNodeWithTag("patient-upload").assertIsDisplayed()
        back();waitFor("patient-begin")
        compose.onNodeWithTag("patient-entry-cin").assertTextContains("")
        compose.onNodeWithTag("patient-scan").assertDoesNotExist()
    }
    @Test fun savedPatientSearchReopensSamePatient() = withFeature {
        enter("UI2-SEARCH");back();waitFor("saved-patients")
        compose.onNodeWithTag("saved-patients").performClick()
        compose.onNodeWithTag("saved-patient-search").performTextInput("NO-SUCH-PATIENT")
        compose.onNodeWithTag("saved-patient-UI2-SEARCH").assertDoesNotExist()
        compose.onNodeWithTag("saved-patient-search").performTextReplacement("SEARCH")
        waitFor("saved-patient-UI2-SEARCH")
        compose.onNodeWithTag("saved-patient-UI2-SEARCH").performClick();waitFor("patient-scan")
        compose.onNodeWithText("UI2-SEARCH",substring=true).assertExists()
    }
    @Test fun cameraPreviewOpensAndBackReturnsToPatient() = withFeature {
        enter();compose.onNodeWithTag("patient-scan").performClick()
        waitFor("camera-capture",30000)
        compose.waitUntil(30000) { compose.onNodeWithTag("camera-capture").fetchSemanticsNode().config
            .let { !it.contains(SemanticsProperties.Disabled) } }
        back();waitFor("patient-scan")
    }
    @Test fun cancellingGalleryKeepsPatientSession() = withFeature {
        enter()
        val monitor=instrumentation.addMonitor(galleryFilter(),
            Instrumentation.ActivityResult(Activity.RESULT_CANCELED,null),true)
        try { compose.onNodeWithTag("patient-upload").performClick();compose.waitForIdle()
            assertEquals(1,monitor.hits);compose.onNodeWithTag("patient-scan").assertIsDisplayed()
        } finally { instrumentation.removeMonitor(monitor) }
    }
    @Test fun realCameraCapturesReadablePhotoAndProcessingReturnsSafely() = withFeature {
        enter("UI2-CAMERA");compose.onNodeWithTag("patient-scan").performClick()
        waitFor("camera-capture",30000)
        compose.waitUntil(30000) { !compose.onNodeWithTag("camera-capture").fetchSemanticsNode().config.contains(SemanticsProperties.Disabled) }
        compose.onNodeWithTag("camera-capture").performClick()
        compose.waitUntil(180000) {
            try {
                compose.onAllNodesWithTag("review-save").fetchSemanticsNodes().isNotEmpty() ||
                    compose.onAllNodesWithTag("processing-error").fetchSemanticsNodes().isNotEmpty()
            } catch (_: IllegalStateException) { false }
        }
        val photo=context.cacheDir.listFiles()!!.filter { it.name.startsWith("scan-") && it.extension=="jpg" }.maxBy { it.lastModified() }
        val bounds=android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds=true }
        android.graphics.BitmapFactory.decodeFile(photo.absolutePath,bounds)
        assertTrue(photo.length()>100);assertTrue(bounds.outWidth>0 && bounds.outHeight>0)
        // The camera is pointed wherever the phone rests, not at a test form.
        // Either review or a recoverable processing error is valid for this scene.
        back();waitFor("patient-scan")
    }
    @Test fun hiddenFlaggedFieldDoesNotReviewUntilVisibleAndProgressSurvivesReopen() = withFeature {
        enter("UI2-SEEN");back();waitFor("patient-begin")
        val containerType=loaded.context.classLoader.loadClass("com.sanad.app.di.AppContainer")
        val container=containerType.getConstructor(Context::class.java).newInstance(loaded.context)
        val service=containerType.getMethod("getRecordService").invoke(container)
        try {
            val draftType=loaded.context.classLoader.loadClass("com.sanad.app.application.dto.RecordDraft")
            val empty=draftType.getConstructor().newInstance()
            val copy=draftType.methods.single { it.name=="copy" }
            val parts=(1..copy.parameterCount).map { draftType.getMethod("component$it").invoke(empty) }.toMutableList()
            parts[0]="UI2-SEEN";parts[4]=mapOf("form_number" to "SEEN-TEST","facility_mobility" to "???")
            val draft=copy.invoke(empty,*parts.toTypedArray())
            val id=call(service,"saveVerified",draft) as String
            fun reviewed():Boolean {
                val item=checkNotNull(call(service,"get",id))
                return item.javaClass.getMethod("getReviewStatus").invoke(item) as Boolean
            }
            assertFalse(reviewed())
            // Seed through a separate Room instance, then reopen the feature so
            // its initial query sees the record without cross-instance caches.
            attach()
            enter("UI2-SEEN")
            compose.waitUntil(15000) { !compose.onNodeWithTag("patient-folder-RecordDetails").fetchSemanticsNode().config.contains(SemanticsProperties.Disabled) }
            compose.onNodeWithTag("patient-folder-RecordDetails").performScrollTo().performClick()
            waitFor("patient-form-$id")
            compose.onNodeWithTag("patient-form-$id").performScrollTo().performClick()
            waitFor("review-group-identification")
            compose.onNodeWithTag("review-group-identification").performScrollTo().performClick()
            compose.onNodeWithTag("saved-field-form_number").performScrollTo().assertExists()
            assertFalse("Opening an unrelated section must not review a hidden warning",reviewed())
            compose.onNodeWithTag("collapse-all").performScrollTo().performClick()
            compose.onNodeWithTag("review-group-facility").performScrollTo().performClick()
            assertFalse("Offscreen fields in an expanded section are still unseen",reviewed())
            compose.onNodeWithTag("saved-field-facility_mobility").performScrollTo().assertIsDisplayed()
            compose.waitUntil(15000) { reviewed() }
            compose.onNodeWithText("???").assertExists()
            back();waitFor("patient-scan")
            assertTrue(reviewed())
        } finally { call(container,"shutdown") }
    }
    @Test fun allEightFormsImportReviewSaveAndOpenOriginalScan() = withFeature {
        enter("UI2-EIGHT-FORMS")
        for((form,filename) in forms) {
            val file=File(context.cacheDir,"ui-import-$form.png")
            android.os.ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(
                "cat /sdcard/Pictures/Sanad-Examples/$filename")).use { input->file.outputStream().use { input.copyTo(it) } }
            require(file.length()>100)
            val monitor=instrumentation.addMonitor(galleryFilter(),
                Instrumentation.ActivityResult(Activity.RESULT_OK,Intent().setData(Uri.fromFile(file))),true)
            val started=android.os.SystemClock.elapsedRealtime()
            try { compose.onNodeWithTag("patient-upload").performClick();waitFor("review-save",180000) }
            finally { instrumentation.removeMonitor(monitor) }
            val processingMs=android.os.SystemClock.elapsedRealtime()-started
            compose.onNodeWithText(title(form),ignoreCase=true).assertExists()
            compose.onNodeWithTag("collapse-all").performClick()
            compose.onNodeWithTag("review-save").performClick()
            try { compose.waitUntil(30000) {
                compose.onAllNodesWithTag("patient-scan").fetchSemanticsNodes().isNotEmpty() ||
                    compose.onAllNodesWithTag("review-error").fetchSemanticsNodes().isNotEmpty()
            } } catch(error:Exception) {
                instrumentation.sendStatus(0,android.os.Bundle().apply {
                    putString("stream","SAVE_TIMEOUT=$form\n"+compose.onRoot().printToString())
                });throw error
            }
            val errors=compose.onAllNodesWithTag("review-error").fetchSemanticsNodes()
            assertTrue("Cannot save $form: "+errors.joinToString { it.config.toString() },errors.isEmpty())
            waitFor("patient-scan",30000)
            android.database.sqlite.SQLiteDatabase.openDatabase(context.getDatabasePath("sanad.db").absolutePath,null,
                android.database.sqlite.SQLiteDatabase.OPEN_READONLY).use { db ->
                db.rawQuery("SELECT record_data FROM `Record` WHERE form_type = ? ORDER BY created_at DESC LIMIT 1",arrayOf(form)).use { cursor ->
                    assertTrue(cursor.moveToFirst());val snapshot=org.json.JSONObject(cursor.getString(0))
                    assertEquals(form,snapshot.getString("form_type"))
                    assertEquals("before_field_processing",snapshot.getString("stage"))
                    assertTrue(snapshot.getJSONObject("fields").length()>0)
                    assertTrue(snapshot.getJSONArray("observations").length()>0)
                }
            }
            compose.onNode(hasScrollToIndexAction()).performScrollToNode(hasTestTag("patient-folder-$form"))
            compose.onNodeWithTag("patient-folder-$form").performClick()
            val record=SemanticsMatcher("saved form row") { it.config.contains(SemanticsProperties.TestTag) && it.config[SemanticsProperties.TestTag].startsWith("patient-form-") }
            compose.onNode(hasScrollToIndexAction()).performScrollToNode(record)
            compose.onAllNodes(record).onFirst().performScrollTo().performClick()
            waitFor("saved-scan-0")
            compose.onNodeWithTag("saved-scan-0").performScrollTo().performClick();waitFor("scan-image-viewport")
            compose.onNodeWithTag("scan-image-viewport").performTouchInput {
                pinch(Offset(centerX-40,centerY),Offset(centerX-140,centerY),Offset(centerX+40,centerY),Offset(centerX+140,centerY),500)
            }
            assertNotEquals("Zoom 100%",compose.onNodeWithTag("scan-image-viewport").fetchSemanticsNode().config[SemanticsProperties.StateDescription])
            compose.onNodeWithTag("scan-image-close").performClick()
            compose.onNodeWithTag("scan-image-viewport").assertDoesNotExist()
            back();waitFor("patient-scan")
            instrumentation.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_UI_FORM=$form:passed,processing_ms=$processingMs\n") })
        }
    }
    companion object {
        val forms=linkedMapOf("RecordDetails" to "01-pregnancy_monitoring.png","MotherHistory" to "02-identification_and_history.png",
            "Pregnancy" to "03-current_pregnancy.png","Delivery" to "04-labor_and_delivery.png",
            "MotherEarlyPP" to "05-early_postpartum_mother.png","NeonateEarlyPN" to "06-early_postnatal_newborn.png",
            "MotherLatePP" to "07-late_postpartum_mother.png","NeonateLatePN" to "08-late_postnatal_newborn.png")
    }
}
