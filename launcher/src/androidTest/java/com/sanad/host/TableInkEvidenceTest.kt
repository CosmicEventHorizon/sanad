package com.sanad.host

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeNotNull
import org.junit.Test

/** Exercises native OpenCV stroke checks without patient data or database writes. */
class TableInkEvidenceTest {
    @Test fun cellTextureIsEmptyButBlackAndBlueWritingRemainVisible() {
        val args=InstrumentationRegistry.getArguments()
        val candidate=args.getString("candidate");val pin=args.getString("certificate_sha256")
        assumeNotNull(candidate,pin)
        val host=InstrumentationRegistry.getInstrumentation().targetContext
        val (context,store)=CandidateOtaValidation.prepare(host,candidate!!,pin!!,isolatedData=true)
        val loaded=FeatureLoader(context,store).load(checkNotNull(store.active()))
        org.opencv.android.OpenCVLoader.initLocal()
        val type=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.InkPresence")
        val reader=type.getField("INSTANCE").get(null)
        val method=type.getMethod("hasInteriorStroke",Bitmap::class.java)
        fun paper():Bitmap {
            val random=java.util.Random(7)
            val bitmap=Bitmap.createBitmap(150,90,Bitmap.Config.ARGB_8888)
            val pixels=IntArray(150*90) {
                val value=(190+random.nextGaussian()*15).toInt().coerceIn(0,255)
                Color.rgb(value,value,value)
            }
            bitmap.setPixels(pixels,0,150,0,0,150,90)
            Canvas(bitmap).apply {
                val rule=Paint().apply { color=Color.BLACK;strokeWidth=3f }
                drawLine(8f,0f,8f,90f,rule);drawLine(0f,8f,150f,8f,rule)
            }
            return bitmap
        }
        fun check(bitmap:Bitmap,expected:Boolean) {
            try { assertEquals(expected,method.invoke(reader,bitmap) as Boolean) }
            finally { bitmap.recycle() }
        }
        check(paper(),false)
        check(paper().also { Canvas(it).drawText("270",25f,60f,Paint(Paint.ANTI_ALIAS_FLAG).apply { color=Color.BLACK;textSize=38f }) },true)
        check(paper().also { Canvas(it).drawLine(65f,28f,65f,62f,Paint().apply { color=Color.BLACK;strokeWidth=4f }) },true)
        check(paper().also { Canvas(it).drawLine(60f,45f,85f,45f,Paint().apply { color=Color.BLUE;strokeWidth=3f }) },true)
    }
}
