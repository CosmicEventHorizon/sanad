package com.sanad.app.infrastructure.ocr

import com.sanad.runtime.OtaAssets
import android.content.Context
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import ai.onnxruntime.OrtEnvironment
import com.sanad.app.domain.service.IFormClassificationService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

class OnDeviceFormClassificationService(private val context: Context) : IFormClassificationService {
    override suspend fun classify(imageUri: String): String = withContext(Dispatchers.Default) {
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
            val index = DayOneClassifier(context,environment,"forms",320).use { it.predict(oriented).first }
            val config = OtaAssets(context).open("models/dayone/form_routing.json").bufferedReader().use { JSONObject(it.readText()) }
            config.getJSONArray("classes").getString(index)
        } finally { oriented.recycle() }
    }
}
