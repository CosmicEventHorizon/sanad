package com.sanad.app.infrastructure.ocr

import android.net.Uri
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.os.Debug
import android.os.SystemClock
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import org.json.JSONArray
import org.json.JSONObject

class Form1PipelineInstrumentedTest {
    @Test
    fun quarterTurnsStayReadableWithinMobileBudget() = runBlocking {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val original = instrumentation.context.assets.open("form1_pipeline_test.jpg").use(BitmapFactory::decodeStream)
        val running = AtomicBoolean(true)
        val peakPssKb = AtomicLong(0)
        val sampler = Thread {
            while (running.get()) {
                peakPssKb.accumulateAndGet(Debug.getPss(), ::maxOf)
                SystemClock.sleep(75)
            }
        }.apply { isDaemon = true; start() }
        val measurements = JSONArray()
        try {
            OnDeviceFormProcessingService(context).use { service ->
                for (angle in listOf(0, 90, 180, 270)) {
                    val matrix = Matrix().apply { postRotate(angle.toFloat()) }
                    val rotated = Bitmap.createBitmap(original, 0, 0, original.width, original.height, matrix, true)
                    val file = File(context.cacheDir, "orientation_budget_$angle.jpg")
                    file.outputStream().use { rotated.compress(Bitmap.CompressFormat.JPEG, 94, it) }
                    if (rotated !== original) rotated.recycle()
                    val started = SystemClock.elapsedRealtime()
                    val fields = service.process(Uri.fromFile(file).toString(), "RecordDetails")
                    val elapsed = SystemClock.elapsedRealtime() - started
                    val formNumber = fields.single { it.key == "form_number" }.value
                    val region = fields.single { it.key == "region" }.value
                    measurements.put(JSONObject().put("angle", angle).put("elapsed_ms", elapsed)
                        .put("form_number", formNumber).put("region", region))
                    assertEquals("Wrong form number at $angle degrees", "S1-00000", formNumber)
                    assertEquals("Wrong region at $angle degrees", "South", region)
                    // 30 s target with headroom for a cold start on a modest phone.
                    assertTrue("Processing exceeded 45 s at $angle degrees: $elapsed ms", elapsed <= 45_000)
                }
            }
            assertTrue("App PSS exceeds 1 GiB: ${peakPssKb.get()} KiB", peakPssKb.get() <= 1_048_576)
        } finally {
            running.set(false)
            sampler.join(1_000)
            original.recycle()
            File(context.cacheDir, "mobile_pipeline_budget.json").writeText(
                JSONObject().put("peak_app_pss_kib", peakPssKb.get()).put("measurements", measurements)
                    .put("note", "Fixture regression only; real camera acceptance is a separate required gate.").toString(2),
            )
        }
    }

    @Test
    fun form1RunsThroughProductionPipeline() = runBlocking {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val image = File(context.cacheDir, "form1_pipeline_test.jpg")
        instrumentation.context.assets.open("form1_pipeline_test.jpg").use { input ->
            image.outputStream().use(input::copyTo)
        }

        OnDeviceFormProcessingService(context).use { service ->
            val fields = service.process(Uri.fromFile(image).toString(), "RecordDetails")
            assertEquals(17, fields.size)
            assertEquals("S1-00000", fields.single { it.key == "form_number" }.value)
            assertEquals("South", fields.single { it.key == "region" }.value)
            assertEquals("Province A", fields.single { it.key == "province" }.value)
            assertEquals("Clinic Atlas", fields.single { it.key == "health_facility_name" }.value)
            assertEquals("other", fields.single { it.key == "health_facility_type" }.value)
            assertEquals("true", fields.single { it.key == "risk_factors_cardiopathy" }.value)
            assertEquals("true", fields.single { it.key == "risk_factors_metrorrhagia" }.value)
            assertTrue(fields.any { it.value.isNotBlank() })
        }
    }
}
