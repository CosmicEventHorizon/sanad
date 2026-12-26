package com.sanad.app.infrastructure.ocr

import kotlin.math.*

/** Extends a free-text crop along observed strokes, without crossing nearby fields. */
internal object FreeTextLineGeometry {
    fun select(strokes:List<OrientedBox>,field:OrientedBox,witness:OrientedBox?,
        neighbors:List<OrientedBox>,seeds:Set<Int>):Set<Int> {
        val line=witness?.takeIf { it.confidence>=.3f && it.height<=max(field.height*3f,24f) &&
            distance(field,it.centerX,it.centerY)<=max(field.height,it.height)*1.5f } ?: field
        val height=max(8f,line.height)
        val extents=strokes.map { project(it,line) }
        val candidates=strokes.indices.filter { i->
            val b=strokes[i];val e=extents[i]
            val y=(e[1]+e[3])*.5f
            abs(y)<=height*.85f && e[3]-e[1]<=height*2.2f &&
                neighbors.none { other->other!=field &&
                    distance(other,b.centerX,b.centerY)+1f<distance(line,b.centerX,b.centerY) }
        }.toSet()
        val selected=seeds.intersect(candidates).toMutableSet()
        if(witness!=null && line===witness) {
            selected.clear()
            selected+=candidates.filter { i->val e=extents[i];
                e[0]<=line.width*.5f+height*.3f && e[2]>=-line.width*.5f-height*.3f }
        }
        if(selected.isEmpty())return emptySet()
        var added:Boolean
        do {
            added=false
            for(i in candidates-selected) {
                val a=extents[i]
                if(selected.any { j->
                    val b=extents[j]
                    val gap=max(0f,max(a[0]-b[2],b[0]-a[2]))
                    gap<=height*2.5f && abs((a[1]+a[3]-b[1]-b[3])*.5f)<=height*.85f
                }) { selected+=i;added=true }
            }
        } while(added)
        return selected
    }

    fun touchesBoundary(ink:OrientedBox,search:OrientedBox):Boolean {
        val b=project(ink,search);val margin=max(3f,ink.height*.12f)
        return b[0]<-search.width*.5f+margin || b[2]>search.width*.5f-margin ||
            b[1]<-search.height*.5f+margin || b[3]>search.height*.5f-margin
    }

    fun safeExtension(previous:OrientedBox?,candidate:OrientedBox,field:OrientedBox,neighbors:List<OrientedBox>):Boolean {
        fun overlap(a:OrientedBox,b:OrientedBox):Float {
            val x=a.axisAlignedBounds();val y=b.axisAlignedBounds()
            return max(0f,min(x[2],y[2])-max(x[0],y[0]))*max(0f,min(x[3],y[3])-max(x[1],y[1]))
        }
        return neighbors.filter { it!=field }.none { other->
            val before=previous?.let { overlap(it,other) } ?: 0f
            overlap(candidate,other)>before+max(4f,other.width*other.height*.03f)
        }
    }

    private fun distance(box:OrientedBox,x:Float,y:Float):Float {
        val dx=x-box.centerX;val dy=y-box.centerY
        return hypot(max(0f,abs(dx*cos(box.angle)+dy*sin(box.angle))-box.width*.5f),
            max(0f,abs(-dx*sin(box.angle)+dy*cos(box.angle))-box.height*.5f))
    }
    private fun project(box:OrientedBox,axis:OrientedBox):FloatArray {
        val dx=box.centerX-axis.centerX;val dy=box.centerY-axis.centerY
        val x=dx*cos(axis.angle)+dy*sin(axis.angle);val y=-dx*sin(axis.angle)+dy*cos(axis.angle)
        val angle=box.angle-axis.angle
        val w=(abs(cos(angle))*box.width+abs(sin(angle))*box.height)*.5f
        val h=(abs(sin(angle))*box.width+abs(cos(angle))*box.height)*.5f
        return floatArrayOf(x-w,y-h,x+w,y+h)
    }
}
