package com.sanad.app.infrastructure.ocr

import kotlin.math.*

/** Associate observed outlines in the photo's own coordinates, without page registration. */
internal object OutlineEvidence {
    data class Match(val box:OrientedBox,val confidence:Float)
    fun relative(anchor:OrientedBox,region:FloatArray):OrientedBox {
        val x=((region[0]+region[2])*.5f-.5f)*anchor.width
        val y=((region[1]+region[3])*.5f-.5f)*anchor.height
        return anchor.copy(centerX=anchor.centerX+x*cos(anchor.angle)-y*sin(anchor.angle),
            centerY=anchor.centerY+x*sin(anchor.angle)+y*cos(anchor.angle),
            width=(region[2]-region[0])*anchor.width,height=(region[3]-region[1])*anchor.height)
    }
    private fun inside(box:OrientedBox,x:Float,y:Float):Boolean {
        val dx=x-box.centerX;val dy=y-box.centerY
        return abs(dx*cos(box.angle)+dy*sin(box.angle))<=box.width*.5f &&
            abs(-dx*sin(box.angle)+dy*cos(box.angle))<=box.height*.5f
    }
    fun locate(anchor:OrientedBox,region:FloatArray,observations:List<OrientedBox>,checkbox:Boolean):Match? {
        val expected=relative(anchor,region)
        val candidates=observations.filter { it.classId==if(checkbox)0 else 1 }.mapNotNull { raw->
            val b=HandwritingFieldMatcher.alignReadingAxis(raw,anchor.angle)
            val rw=b.width/max(1f,expected.width);val rh=b.height/max(1f,expected.height)
            val distance=hypot(b.centerX-expected.centerX,b.centerY-expected.centerY)
            if(b.confidence<.25f || min(rw,rh)<.4f || max(rw,rh)>(if(checkbox)2.5f else 3f))return@mapNotNull null
            if(checkbox) {
                if(distance>max(10f,max(expected.width,expected.height)*.8f))return@mapNotNull null
            } else if(!inside(b,expected.centerX,expected.centerY) || inside(b,anchor.centerX,anchor.centerY))return@mapNotNull null
            val cost=distance/max(8f,min(expected.width,expected.height))+.6f*(abs(ln(rw))+abs(ln(rh)))
            cost to b
        }
        val box=candidates.minByOrNull { it.first }?.second ?: return null
        val factor=if(checkbox)1.16f else .94f
        return Match(box.copy(width=box.width*factor,height=box.height*factor),min(.5f,min(anchor.confidence,box.confidence)))
    }
}
