package com.sanad.app.infrastructure.ocr

import kotlin.math.ceil
import kotlin.math.floor

/** Pure geometry shared by template/anchor warps; declines unsafe transforms, never a photo. */
internal object PageWarpCanvas {
    data class Fit(val matrix: DoubleArray, val width: Int, val height: Int, val offsetX: Float, val offsetY: Float)

    fun multiply(a: DoubleArray, b: DoubleArray) = DoubleArray(9) { i ->
        (0..2).sumOf { k -> a[(i/3)*3+k]*b[k*3+i%3] }
    }

    fun fit(matrix: DoubleArray, width: Int, height: Int): Fit? {
        require(matrix.size==9 && width>0 && height>0)
        val corners=listOf(0.0 to 0.0, width-1.0 to 0.0, width-1.0 to height-1.0, 0.0 to height-1.0)
        val divisors=corners.map { (x,y) -> matrix[6]*x+matrix[7]*y+matrix[8] }
        if(divisors.any { !it.isFinite() || kotlin.math.abs(it)<1e-6 || it*divisors[0]<=0 })return null
        val projected=corners.mapIndexed { i,(x,y) ->
            (matrix[0]*x+matrix[1]*y+matrix[2])/divisors[i] to (matrix[3]*x+matrix[4]*y+matrix[5])/divisors[i]
        }
        if(projected.any { !it.first.isFinite() || !it.second.isFinite() })return null
        val left=minOf(0.0,floor(projected.minOf { it.first }))
        val top=minOf(0.0,floor(projected.minOf { it.second }))
        val right=maxOf(1653.0,ceil(projected.maxOf { it.first }))
        val bottom=maxOf(2338.0,ceil(projected.maxOf { it.second }))
        val w=right-left+1;val h=bottom-top+1
        if(w>4096 || h>4096 || w*h>8_000_000)return null
        val shift=doubleArrayOf(1.0,0.0,-left,0.0,1.0,-top,0.0,0.0,1.0)
        return Fit(multiply(shift,matrix),w.toInt(),h.toInt(),if(left==0.0)0f else (-left).toFloat(),if(top==0.0)0f else (-top).toFloat())
    }
}
