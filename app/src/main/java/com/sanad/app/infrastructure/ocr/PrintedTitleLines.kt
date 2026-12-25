package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import kotlin.math.ceil
import kotlin.math.roundToInt

/** Printed heading/subtitle separation by ink, never fixed page coordinates. */
internal object PrintedTitleLines {
    fun split(source: Bitmap, maximum: Int): List<Bitmap> {
        val width = source.width; val height = source.height
        val pixels = IntArray(width*height)
        source.getPixels(pixels, 0, width, 0, 0, width, height)
        val gray = IntArray(pixels.size) { i ->
            val p=pixels[i]; (.299*Color.red(p)+.587*Color.green(p)+.114*Color.blue(p)).roundToInt()
        }
        return boxes(gray,width,height,maximum).map { box->
            if(box.contentEquals(intArrayOf(0,0,width,height)))source
            else Bitmap.createBitmap(source,box[0],box[1],box[2],box[3])
        }
    }

    fun boxes(gray:IntArray,width:Int,height:Int,maximum:Int):List<IntArray> {
        require(width>0 && height>0 && gray.size==width*height && maximum>0)
        // A local mean follows paper colour and smooth shadows. A global
        // threshold can mistake the dark half of the paper for text.
        val radius=minOf(15,maxOf(5,kotlin.math.round(height*.25).toInt()))
        val paddedWidth=width+radius*2;val paddedHeight=height+radius*2
        val stride=paddedWidth+1
        val integral=DoubleArray(stride*(paddedHeight+1))
        for(y in 0 until paddedHeight) {
            var sum=0.0
            val yy=(y-radius).coerceIn(0,height-1)
            for(x in 0 until paddedWidth) {
                sum+=gray[yy*width+(x-radius).coerceIn(0,width-1)]
                integral[(y+1)*stride+x+1]=integral[y*stride+x+1]+sum
            }
        }
        val window=radius*2+1;val area=(window*window).toDouble()
        val ink=BooleanArray(gray.size)
        for(y in 0 until height)for(x in 0 until width) {
            val sum=integral[(y+window)*stride+x+window]-integral[y*stride+x+window]-
                integral[(y+window)*stride+x]+integral[y*stride+x]
            ink[y*width+x]=gray[y*width+x]<sum/area-10.0
        }
        val rows=IntArray(height)
        ink.forEachIndexed { i,value->if(value)rows[i/width]++ }
        val spans=mutableListOf<MutableList<Int>>()
        val gap=maxOf(2,kotlin.math.round(height*.025).toInt())
        // Thin page edges must not join a heading to its shorter role subtitle.
        val minimumInk=maxOf(2,ceil(width*.004).toInt(),ceil(rows.maxOrNull()!!*.05).toInt())
        for(y in 0 until height)if(rows[y]>=minimumInk) {
            if(spans.isEmpty() || y-spans.last().last()-1>gap)spans.add(mutableListOf(y))
            else spans.last().add(y)
        }
        val whole=intArrayOf(0,0,width,height)
        if(spans.isEmpty() || spans.size>maximum)return listOf(whole)
        val output=mutableListOf<IntArray>()
        for(span in spans) {
            if(span.size<2)continue
            var left=width;var right=-1
            for(y in span.first()..span.last())for(x in 0 until width)
                if(ink[y*width+x]) { left=minOf(left,x);right=maxOf(right,x) }
            left=maxOf(0,left-3);right=minOf(width,right+4)
            val top=maxOf(0,span.first()-4);val bottom=minOf(height,span.last()+5)
            if(right-left>=5)output+=intArrayOf(left,top,right-left,bottom-top)
        }
        return output.ifEmpty { listOf(whole) }
    }
}
