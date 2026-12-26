package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Rect
import org.opencv.imgproc.Imgproc

/** Split separated handwritten lines before a single-line recognizer squashes them together. */
internal object OcrTextLines {
    private fun adaptiveRanges(rows: IntArray,mask: ByteArray,width: Int): List<IntRange>? {
        val threshold=maxOf(2.0,(rows.maxOrNull() ?: 0)*.20)
        val bands=mutableListOf<IntRange>();var start=-1
        for(y in 0..rows.size) {
            val active=y<rows.size && rows[y]>=threshold
            if(active && start<0)start=y
            if(!active && start>=0) { bands.add(start until y);start=-1 }
        }
        val merged=mutableListOf<IntRange>()
        for(band in bands) {
            val previous=merged.lastOrNull()
            if(previous!=null && band.first-previous.last-1<=2)merged[merged.lastIndex]=previous.first..band.last
            else merged.add(band)
        }
        val total=rows.sum().coerceAtLeast(1)
        val substantial=merged.filter { it.count()>=8 && it.sumOf { y->rows[y] }>=total*.25 }
        if(substantial.size!=2)return null
        var left=width;var right=0
        mask.forEachIndexed { i,p->if(p.toInt()!=0){left=minOf(left,i%width);right=maxOf(right,i%width)} }
        val span=(right-left).coerceAtLeast(1)
        val allocated=mutableListOf<Mat>();fun mat()=Mat().also(allocated::add)
        try {
            val image=Mat(rows.size,width,CvType.CV_8U).also(allocated::add);image.put(0,0,mask)
            for(band in substantial) {
                var x1=width;var x2=0
                for(y in band)for(x in 0 until width)if(mask[y*width+x].toInt()!=0){x1=minOf(x1,x);x2=maxOf(x2,x)}
                if(x2-x1<span*.6)return null
                val area=band.sumOf { rows[it] }
                if(area.toDouble()/(band.count()*(x2-x1+1))>.65)return null
                val sub=image.submat(Rect(0,band.first,width,band.count())).also(allocated::add)
                val labels=mat();val stats=mat();val centers=mat()
                val count=Imgproc.connectedComponentsWithStats(sub,labels,stats,centers)
                if((1 until count).none { i->val h=stats.get(i,Imgproc.CC_STAT_HEIGHT)[0]
                    h>=band.count()*.5 && stats.get(i,Imgproc.CC_STAT_WIDTH)[0]<=h*8 && stats.get(i,Imgproc.CC_STAT_AREA)[0]>=maxOf(4.0,area*.02) })return null
            }
            val boundary=(substantial[0].last+substantial[1].first)/2
            val labels=mat();val stats=mat();val centers=mat()
            val count=Imgproc.connectedComponentsWithStats(image,labels,stats,centers)
            val ids=IntArray(mask.size);labels.get(0,0,ids);val before=IntArray(count)
            for(i in 0 until boundary*width)before[ids[i]]++
            var bridged=0.0
            for(i in 1 until count) {
                val area=stats.get(i,Imgproc.CC_STAT_AREA)[0]
                if(minOf(before[i].toDouble(),area-before[i])>=maxOf(3.0,area*.05))bridged+=area
            }
            if(bridged>total*.12)return null
            return listOf(0 until boundary,boundary until rows.size)
        }finally{allocated.asReversed().forEach(Mat::release)}
    }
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

    fun split(crop: Bitmap): List<Bitmap> = split(crop,false)

    fun split(crop: Bitmap,singleLine:Boolean): List<Bitmap> {
        // Detected line geometry is stronger evidence than horizontal ink bands:
        // a tilted sentence can occupy two bands while remaining a single line.
        if(singleLine)return listOf(crop)
        val pixels=IntArray(crop.width*crop.height);crop.getPixels(pixels,0,crop.width,0,0,crop.width,crop.height)
        val light=pixels.map { .299*Color.red(it)+.587*Color.green(it)+.114*Color.blue(it) }.sorted()
        val position=(light.size-1)*.85;val lower=position.toInt();val upper=kotlin.math.ceil(position).toInt()
        val bright=light[lower]+(light[upper]-light[lower])*(position-lower)
        fun median(values: List<Int>): Double { val a=values.sorted();val n=a.size;return if(n%2==1)a[n/2].toDouble() else (a[n/2-1]+a[n/2])*.5 }
        val paper=pixels.filter { .299*Color.red(it)+.587*Color.green(it)+.114*Color.blue(it)>=bright }
        val br=median(paper.map { Color.blue(it)-Color.red(it) });val bg=median(paper.map { Color.blue(it)-Color.green(it) })
        fun blue(p: Int)=Color.blue(p)-Color.red(p)-br>25 && Color.blue(p)-Color.green(p)-bg>12
        val blue=pixels.count(::blue)
        val rows=IntArray(crop.height)
        val mask=ByteArray(pixels.size)
        pixels.forEachIndexed { i,p ->
            val ink=if(blue>=20)blue(p) else .299*Color.red(p)+.587*Color.green(p)+.114*Color.blue(p)<minOf(170.0,bright-35)
            if(ink) { rows[i/crop.width]++;mask[i]=1 }
        }
        val original=ranges(rows,crop.width)
        val ranges=if(original.size==1)adaptiveRanges(rows,mask,crop.width) ?: original else original
        if(ranges.size==1) return listOf(crop)
        return ranges.map { Bitmap.createBitmap(crop,0,it.first,crop.width,it.count()) }
    }
}
