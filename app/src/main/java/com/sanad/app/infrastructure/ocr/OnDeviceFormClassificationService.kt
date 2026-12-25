package com.sanad.app.infrastructure.ocr

import com.sanad.runtime.OtaAssets
import android.content.Context
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import com.sanad.app.domain.model.FormClassification
import androidx.exifinterface.media.ExifInterface
import ai.onnxruntime.OrtEnvironment
import com.sanad.app.domain.service.IFormClassificationService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import org.json.JSONArray
import java.io.File
import kotlinx.coroutines.CancellationException

class OnDeviceFormClassificationService(private val context: Context) : IFormClassificationService {
    @Volatile private var diagnostic = "{}"
    private var diagnosticDirectory: File? = null
    fun getClassificationDiagnostic(): String = diagnostic
    fun setDiagnosticDirectory(path: String) {
        val target=File(path).canonicalFile
        val cache=context.cacheDir.canonicalFile
        require(target!=cache && target.toPath().startsWith(cache.toPath()))
        if(target.exists())check(target.deleteRecursively())
        check(target.mkdirs());diagnosticDirectory=target
    }

    override suspend fun classify(imageUri: String): String = classifyWithEvidence(imageUri).formType

    override suspend fun classifyWithEvidence(imageUri: String): FormClassification = withContext(Dispatchers.Default) {
        val uri = Uri.parse(imageUri)
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)!!.use { BitmapFactory.decodeStream(it,null,bounds) }
        val options = BitmapFactory.Options().apply {
            inSampleSize = 1
            while (maxOf(bounds.outWidth,bounds.outHeight)/inSampleSize > 2048) inSampleSize *= 2
        }
        var bitmap = context.contentResolver.openInputStream(uri)!!.use { BitmapFactory.decodeStream(it,null,options) } ?: error("Unable to decode form")
        val exif = context.contentResolver.openInputStream(uri)!!.use { ExifInterface(it).rotationDegrees }
        if (exif != 0) {
            val rotated = android.graphics.Bitmap.createBitmap(bitmap,0,0,bitmap.width,bitmap.height,Matrix().apply { postRotate(exif.toFloat()) },true)
            if (rotated !== bitmap) bitmap.recycle()
            bitmap = rotated
        }
        val environment = OrtEnvironment.getEnvironment()
        val oriented = OnDeviceDocumentOrientation(context,environment).correct(bitmap)
        if (oriented !== bitmap) bitmap.recycle()
        try {
            val scores = DayOneClassifier(context,environment,"forms",320).use { it.predictScores(oriented) }
            val routes = OtaAssets(context).open("models/dayone/form_routing.json").bufferedReader().use { JSONObject(it.readText()) }.getJSONArray("classes")
            require(routes.length()==scores.size) { "Form-classifier classes do not match routing" }
            val prior=(scores.indices).associate { routes.getString(it) to scores[it] }
            val original=prior.maxBy { it.value }.key
            val result=JSONObject().put("classifier_form",original).put("classifier_scores",JSONObject(prior))
            try {
                val fusionConfig=OtaAssets(context).open("models/form_title_fusion.json").bufferedReader().use { JSONObject(it.readText()) }
                val evidence=FormTitleEvidence(fusionConfig)
                val headings=OnDeviceFormTitleReader(context,environment).read(oriented,evidence,diagnosticDirectory)
                val decision=evidence.fuse(prior,headings.witnesses)
                result.put("title",headings.diagnostic).put("form",decision.form).put("confidence",decision.confidence)
                    .put("reason",decision.reason).put("needs_review",decision.needsReview).put("scores",JSONObject(decision.scores))
                val supports=JSONArray()
                decision.witnesses.forEach { (witness,match)->supports.put(JSONObject().put("text",witness.text)
                    .put("supported_forms",JSONArray(match.supportedForms.toList())).put("quality",match.quality)) }
                result.put("accepted_title_evidence",supports)
                    .put("effective_supported_forms",JSONArray(decision.effectiveSupportedForms.toList()))
                diagnostic=result.toString()
                FormClassification(decision.form,decision.confidence,decision.needsReview)
            } catch(cancelled:CancellationException) { throw cancelled }
            catch(error:Exception) {
                // Incomplete OTA assets or a reader failure must not reject a scan.
                // Missing title evidence is explicitly reviewable, never confident confirmation.
                result.put("form",original).put("confidence",minOf(.5f,prior.getValue(original)))
                    .put("reason","title_reader_unavailable").put("needs_review",true)
                    .put("title_error",error.javaClass.simpleName)
                diagnostic=result.toString()
                FormClassification(original,minOf(.5f,prior.getValue(original)),true)
            }
        } finally { oriented.recycle() }
    }
}
