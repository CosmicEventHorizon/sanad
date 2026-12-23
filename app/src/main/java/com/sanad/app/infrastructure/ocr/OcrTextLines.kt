package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color

/** Split separated handwritten lines before a single-line recognizer squashes them together. */
internal object OcrTextLines {
    fun ranges(inkRows: IntArray, width: Int): List<IntRange> {
        val bands=mutableListOf<IntRange>(); var start=-1
        for (y in 0..inkRows.size) {
            val active=y<inkRows.size && inkRows[y]>=maxOf(2,width/150)
            if (active && start<0) start=y
            if (!active && start>=0) { bands.add(start until y); start=-1 }
        }
        if (bands.isEmpty()) return listOf(inkRows.indices)
        val substantial=bands.filter { it.count()>=4 }
        if (substantial.size<2) return listOf(inkRows.indices)
        val gap=maxOf(4,substantial.map { it.count() }.sorted()[substantial.size/2]/2)
        val merged=mutableListOf<IntRange>()
        for (band in bands) {
            val previous=merged.lastOrNull()
            if (previous!=null && band.first-previous.last-1<=gap) merged[merged.lastIndex]=previous.first..band.last
            else merged.add(band)
        }
        // Dots/accents aren't separate text lines; leave ambiguous crops intact.
        if (merged.size !in 2..4 || merged.any { it.count()<8 }) return listOf(inkRows.indices)
        return merged.mapIndexed { index,band ->
            val top=if(index==0) 0 else (merged[index-1].last+band.first)/2
            val bottom=if(index==merged.lastIndex) inkRows.lastIndex else (band.last+merged[index+1].first)/2-1
            top..bottom
        }
    }

    fun split(crop: Bitmap): List<Bitmap> {
        val pixels=IntArray(crop.width*crop.height);crop.getPixels(pixels,0,crop.width,0,0,crop.width,crop.height)
        val blue=pixels.count { Color.blue(it)-Color.red(it)>25 && Color.blue(it)-Color.green(it)>12 }
        val rows=IntArray(crop.height)
        pixels.forEachIndexed { i,p ->
            val ink=if(blue>=20) Color.blue(p)-Color.red(p)>25 && Color.blue(p)-Color.green(p)>12
                else .299*Color.red(p)+.587*Color.green(p)+.114*Color.blue(p)<110
            if(ink) rows[i/crop.width]++
        }
        val ranges=ranges(rows,crop.width)
        if(ranges.size==1) return listOf(crop)
        return ranges.map { Bitmap.createBitmap(crop,0,it.first,crop.width,it.count()) }
    }
}
