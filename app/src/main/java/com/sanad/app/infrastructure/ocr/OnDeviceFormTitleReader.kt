package com.sanad.app.infrastructure.ocr

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Rect
import android.os.SystemClock
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import com.sanad.runtime.OtaAssets
import org.json.JSONArray
import org.json.JSONObject
import org.opencv.android.OpenCVLoader
import java.io.File
import java.nio.FloatBuffer
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin

/** Shared one-class YOLO title detector; detector and printed OCR live sequentially. */
internal class OnDeviceFormTitleReader(private val context: Context, private val environment: OrtEnvironment) {
    private val loader=AssetOnnxSessionLoader(context,environment)
    data class Result(val witnesses:List<TitleWitness>, val diagnostic:JSONObject)

    fun read(source:Bitmap, matcher:FormTitleEvidence, directory:File?):Result {
        val config=OtaAssets(context).open("models/form_title_detector.json").bufferedReader().use { JSONObject(it.readText()) }
        val started=SystemClock.elapsedRealtime()
        val budget=config.getLong("budget_ms")
        val detected=detect(source,config)
        check(OpenCVLoader.initLocal()) { "OpenCV initialization failed" }
        val readings=JSONArray();val witnesses=mutableListOf<TitleWitness>()
        OnDevicePpOcrRecognizer(context,environment).use { reader->
            for((index,box) in detected.withIndex()) {
                if(SystemClock.elapsedRealtime()-started>=budget)break
                val crop=rectify(source,box,config)
                try {
                    val options=mutableListOf<TitleWitness>()
                    for(turn in listOf(0,180)) {
                        if(SystemClock.elapsedRealtime()-started>=budget)break
                        val view=if(turn==0)crop else Bitmap.createBitmap(crop,0,0,crop.width,crop.height,
                            Matrix().apply { postRotate(180f) },true)
                        try {
                            val lines=PrintedTitleLines.split(view,config.getInt("maximum_ocr_lines"))
                            val results=try {
                                lines.mapIndexed { line,bitmap->
                                    reader.recognize(bitmap,config.getString("ocr_directory"),diagnosticView={ actual->
                                        directory?.let { folder->
                                            folder.mkdirs()
                                            File(folder,"title_${index}_${turn}_line_$line.png").outputStream().use {
                                                actual.compress(Bitmap.CompressFormat.PNG,100,it)
                                            }
                                        }
                                    })
                                }
                            } finally { lines.filter { it!==view }.forEach(Bitmap::recycle) }
                            val text=results.joinToString(" ") { it.text }.trim()
                            val confidence=results.filter { it.text.isNotBlank() }.minOfOrNull { it.confidence } ?: 0f
                            val readable=results.filter { it.text.isNotBlank() }
                            val candidates=(1 until (1 shl readable.size)).map { mask->
                                val subset=readable.filterIndexed { line,_->mask and (1 shl line)!=0 }
                                TitleWitness(subset.joinToString(" ") { it.text },box.confidence,subset.minOf { it.confidence })
                            }
                            options+=candidates
                            val lineReadings=JSONArray()
                            results.forEach { lineReadings.put(JSONObject().put("text",it.text).put("confidence",it.confidence)) }
                            readings.put(JSONObject().put("candidate",index).put("rotation_degrees",turn)
                                .put("text",text).put("detector_confidence",box.confidence).put("ocr_confidence",confidence)
                                .put("lines",lineReadings)
                                .put("supported_forms",JSONArray(matcher.match(text)?.supportedForms?.toList() ?: emptyList<String>())))
                            if(candidates.any { option->val match=matcher.match(option.text)
                                match!=null && !match.contradictory && match.quality>=.9 && option.ocrConfidence>=.8f })break
                        } finally { if(view!==crop)view.recycle() }
                    }
                    witnesses+=options
                } finally { crop.recycle() }
            }
        }
        val boxes=JSONArray()
        detected.forEach { box->boxes.put(JSONObject().put("center_x",box.centerX).put("center_y",box.centerY)
            .put("width",box.width).put("height",box.height).put("angle",box.angle).put("confidence",box.confidence)) }
        return Result(witnesses,JSONObject().put("detected_titles",boxes).put("ocr_readings",readings)
            .put("seconds",(SystemClock.elapsedRealtime()-started)/1000.0)
            .put("budget_exhausted",SystemClock.elapsedRealtime()-started>=budget))
    }

    private fun detect(source:Bitmap,config:JSONObject):List<OrientedBox> {
        val size=config.getInt("input_size")
        val scale=minOf(size.toFloat()/source.width,size.toFloat()/source.height)
        val width=kotlin.math.round(source.width*scale).toInt().coerceAtLeast(1)
        val height=kotlin.math.round(source.height*scale).toInt().coerceAtLeast(1)
        val left=(size-width)/2;val top=(size-height)/2
        val prepared=Bitmap.createBitmap(size,size,Bitmap.Config.ARGB_8888)
        Canvas(prepared).apply {
            drawColor(Color.rgb(114,114,114))
            drawBitmap(source,null,Rect(left,top,left+width,top+height),Paint(Paint.FILTER_BITMAP_FLAG))
        }
        val plane=size*size;val colors=IntArray(plane)
        prepared.getPixels(colors,0,size,0,0,size,size);prepared.recycle()
        val pixels=FloatArray(3*plane)
        for(i in colors.indices) {
            pixels[i]=Color.red(colors[i])/255f
            pixels[plane+i]=Color.green(colors[i])/255f
            pixels[2*plane+i]=Color.blue(colors[i])/255f
        }
        val candidates=mutableListOf<OrientedBox>()
        loader.load(config.getString("model")).use { session->
            OnnxTensor.createTensor(environment,FloatBuffer.wrap(pixels),longArrayOf(1,3,size.toLong(),size.toLong())).use { input->
                session.run(mapOf(session.inputNames.first() to input)).use { result->
                    val tensor=result[0] as OnnxTensor;val shape=tensor.info.shape
                    require(shape.size==3 && shape[0]==1L && shape[1]==6L) { "Expected one-class title OBB detector" }
                    val count=shape[2].toInt();val values=tensor.floatBuffer.let { FloatArray(it.remaining()).also(it::get) }
                    for(i in 0 until count) {
                        val confidence=values[4*count+i]
                        if(!confidence.isFinite() || confidence<config.getDouble("confidence_threshold"))continue
                        var bw=values[2*count+i]/scale;var bh=values[3*count+i]/scale
                        var angle=values[5*count+i]
                        if(bh>bw) { val previous=bw;bw=bh;bh=previous;angle+=(Math.PI/2).toFloat() }
                        while(angle>Math.PI/2)angle-=Math.PI.toFloat()
                        while(angle< -Math.PI/2)angle+=Math.PI.toFloat()
                        val box=OrientedBox((values[i]-left)/scale,(values[count+i]-top)/scale,bw,bh,angle,confidence)
                        if(listOf(box.centerX,box.centerY,bw,bh,angle).all(Float::isFinite) && bw>=8 && bh>=4)candidates+=box
                    }
                }
            }
        }
        val selected=mutableListOf<OrientedBox>()
        for(candidate in candidates.sortedByDescending { it.confidence }) {
            if(selected.any { overlap(it,candidate)>config.getDouble("iou_threshold") })continue
            selected+=candidate
            if(selected.size>=config.getInt("maximum_detections"))break
        }
        return selected
    }

    private fun overlap(a:OrientedBox,b:OrientedBox):Double {
        val first=a.axisAlignedBounds();val second=b.axisAlignedBounds()
        val intersection=max(0f,minOf(first[2],second[2])-maxOf(first[0],second[0])) *
            max(0f,minOf(first[3],second[3])-maxOf(first[1],second[1]))
        val union=(first[2]-first[0])*(first[3]-first[1])+(second[2]-second[0])*(second[3]-second[1])-intersection
        return (intersection/max(union,1f)).toDouble()
    }

    private fun rectify(source:Bitmap,box:OrientedBox,config:JSONObject):Bitmap {
        val width=box.width+max(4f,box.height*.15f)*2
        val height=box.height+max(3f,box.height*.15f)*2
        val rawWidth=width.toInt().coerceAtLeast(8)
        val rawHeight=height.toInt().coerceAtLeast(8)
        val factor=minOf(1.0,source.width*2.0/rawWidth,source.height*2.0/rawHeight,
            config.getInt("maximum_crop_side").toDouble()/maxOf(rawWidth,rawHeight),
            kotlin.math.sqrt(config.getInt("maximum_crop_pixels").toDouble()/rawWidth/rawHeight))
        val outputWidth=(rawWidth*factor).toInt().coerceAtLeast(8)
        val outputHeight=(rawHeight*factor).toInt().coerceAtLeast(8)
        val cosine=cos(box.angle);val sine=sin(box.angle)
        val xs=floatArrayOf(-.5f,.5f,.5f,-.5f);val ys=floatArrayOf(-.5f,-.5f,.5f,.5f)
        val points=FloatArray(8)
        for(i in 0..3) {
            points[2*i]=box.centerX+xs[i]*width*cosine-ys[i]*height*sine
            points[2*i+1]=box.centerY+xs[i]*width*sine+ys[i]*height*cosine
        }
        val destination=floatArrayOf(0f,0f,outputWidth.toFloat(),0f,outputWidth.toFloat(),outputHeight.toFloat(),0f,outputHeight.toFloat())
        val transform=Matrix().apply { check(setPolyToPoly(points,0,destination,0,4)) }
        return Bitmap.createBitmap(outputWidth,outputHeight,Bitmap.Config.ARGB_8888).also { output->
            Canvas(output).apply { drawColor(Color.WHITE);drawBitmap(source,transform,Paint(Paint.FILTER_BITMAP_FLAG)) }
        }
    }
}
