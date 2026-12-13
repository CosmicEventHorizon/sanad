package com.sanad.host

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.content.Intent
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import com.sanad.runtime.UpdateProgress
import com.sanad.runtime.OtaManifest
import kotlinx.coroutines.CompletableDeferred
import org.json.JSONObject
import org.json.JSONArray
import java.io.File
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.delay
import org.junit.After
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class BackgroundDownloadInstrumentedTest {
    @get:Rule val notifications = GrantPermissionRule.grant(Manifest.permission.POST_NOTIFICATIONS)
    private val context get() = InstrumentationRegistry.getInstrumentation().targetContext
    private val part get() = File(context.filesDir, "ota/objects/foreground-service-test.part")
    private fun waitUntil(condition: () -> Boolean) {
        val deadline = android.os.SystemClock.elapsedRealtime() + 30000
        while (!condition()) {
            if (android.os.SystemClock.elapsedRealtime() > deadline) fail("Background update condition timed out")
            Thread.sleep(100)
        }
    }
    private fun notification(): Notification? = context.getSystemService(NotificationManager::class.java)
        .activeNotifications.firstOrNull { it.id == OtaDownloadService.NOTIFICATION_ID }?.notification

    @After fun cleanup() {
        context.stopService(Intent(context, OtaDownloadService::class.java))
        InstrumentationRegistry.getInstrumentation().waitForIdleSync()
        context.getSystemService(NotificationManager::class.java).cancel(OtaDownloadService.NOTIFICATION_ID)
        OtaDownloadService.preparer = OtaDownloadService.productionPreparer
        OtaDownloads.mutable.value = DownloadState.Idle
        context.getSharedPreferences("ota_download", 0).edit().putBoolean("paused", false).apply()
        part.delete()
    }
    @Test fun progressSurvivesBackgroundAndRecreationAndNotificationCanPauseResume() {
        part.parentFile!!.mkdirs(); part.delete()
        context.getSharedPreferences("ota_download", 0).edit().putBoolean("paused", false).apply()
        OtaDownloads.mutable.value = DownloadState.Idle
        val starts = AtomicInteger()
        val ticks = AtomicInteger()
        OtaDownloadService.preparer = { _, callback ->
            starts.incrementAndGet()
            while (true) {
                part.appendText("x")
                callback(UpdateProgress("Downloading required files…", part.length(), 1000, false))
                ticks.incrementAndGet()
                delay(300)
            }
            @Suppress("UNREACHABLE_CODE") error("Stopped by cancellation")
        }
        ActivityScenario.launch(MainActivity::class.java).use { activity ->
            waitUntil { notification()?.extras?.getInt(Notification.EXTRA_PROGRESS, 0)?.let { it > 0 } == true }
            val initial = ticks.get()
            activity.moveToState(Lifecycle.State.CREATED)
            waitUntil { ticks.get() >= initial + 3 }
            assertTrue(notification()!!.flags and Notification.FLAG_ONGOING_EVENT != 0)
            val action = notification()!!.actions.single { it.title.toString() == "Pause" }
            action.actionIntent.send()
            waitUntil { OtaDownloads.state.value is DownloadState.Paused && notification()?.actions?.any { it.title.toString() == "Resume" } == true }
            val saved = part.length()
            Thread.sleep(600)
            assertEquals(saved, part.length())
            notification()!!.actions.single { it.title.toString() == "Resume" }.actionIntent.send()
            waitUntil { starts.get() == 2 && part.length() > saved }
            activity.moveToState(Lifecycle.State.RESUMED)
            val count = starts.get()
            val tick = ticks.get()
            activity.recreate()
            waitUntil { ticks.get() > tick }
            assertEquals("Rotation must not create a second downloader", count, starts.get())
        }
        val afterClose = ticks.get()
        waitUntil { ticks.get() > afterClose + 1 }
        assertNotNull("Notification remains after the Activity is destroyed", notification())
    }
    @Test fun completedBackgroundDownloadPostsAnOpenAppNotification() {
        val files = JSONArray()
        for (path in listOf("feature.apk", "models/test.onnx", "forms/test/spec.json")) files.put(JSONObject()
            .put("path", path).put("sha256", "0".repeat(64)).put("bytes", 1).put("drive_id", "local_test_id"))
        val manifest = OtaManifest.parse(JSONObject().put("schema", 1).put("release", "service-test").put("sequence", 1)
            .put("min_host_api", 1).put("max_host_api", 1).put("files", files).toString())
        context.getSharedPreferences("ota_download", 0).edit().putBoolean("paused", false).apply()
        OtaDownloads.mutable.value = DownloadState.Idle
        val finish = CompletableDeferred<Unit>()
        OtaDownloadService.preparer = { _, callback ->
            callback(UpdateProgress("Downloading required files…", 1, 3, false))
            finish.await()
            manifest
        }
        ActivityScenario.launch(MainActivity::class.java).use { activity ->
            waitUntil { OtaDownloads.state.value is DownloadState.Running }
            activity.moveToState(Lifecycle.State.CREATED)
            finish.complete(Unit)
            waitUntil { OtaDownloads.state.value is DownloadState.Downloaded && notification()?.extras?.getString(Notification.EXTRA_TITLE) == "Sanad update downloaded" }
            assertNotNull(notification()!!.contentIntent)
            assertEquals(0, notification()!!.flags and Notification.FLAG_ONGOING_EVENT)
        }
    }

}
