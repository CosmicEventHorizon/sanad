package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test

class PrintedTitleLinesTest {
    @Test fun thinPageEdgeDoesNotJoinHeadingAndShortRoleSubtitle() {
        val width=440;val height=80;val gray=IntArray(width*height) { 220 }
        for(y in 0 until height)for(x in 0..4)gray[y*width+x]=15
        for(y in 12..26)for(x in 20..420)gray[y*width+x]=15
        for(y in 51..60)for(x in 150..260)gray[y*width+x]=15
        val boxes=PrintedTitleLines.boxes(gray,width,height,3)
        assertEquals(2,boxes.size)
        assertTrue(boxes.all { it[3]<30 })
        assertTrue(boxes[0][1]<=12 && boxes[0][1]+boxes[0][3]>26)
        assertTrue(boxes[1][1]<=51 && boxes[1][1]+boxes[1][3]>60)
    }
    @Test fun smoothDarkShadowsDoNotBecomeAnExtraTextLine() {
        val width=400;val height=90
        val gray=IntArray(width*height) { i->(60+(i%width)*.20+(i/width)*.6).toInt() }
        for(y in 20..28)for(x in 20..370)gray[y*width+x]=12
        for(y in 56..63)for(x in 20..130)gray[y*width+x]=12
        val boxes=PrintedTitleLines.boxes(gray,width,height,3)
        assertEquals(2,boxes.size)
        assertTrue(boxes.all { it[3]<25 })
        assertTrue(boxes[0][1]<=20 && boxes[0][1]+boxes[0][3]>28)
        assertTrue(boxes[1][1]<=56 && boxes[1][1]+boxes[1][3]>63)
    }
    @Test fun anAccentAboveAHeadingStaysInItsLineCrop() {
        val width=300;val height=60;val gray=IntArray(width*height) { 200 }
        for(y in 19..27)for(x in 20..280)gray[y*width+x]=15
        for(y in 15..16)for(x in 55..65)gray[y*width+x]=15
        val boxes=PrintedTitleLines.boxes(gray,width,height,3)
        assertEquals(1,boxes.size)
        assertTrue(boxes[0][1]<=15)
    }
    @Test fun blankOrOverlyAmbiguousCropsAreRetainedWhole() {
        assertArrayEquals(intArrayOf(0,0,120,50),PrintedTitleLines.boxes(IntArray(120*50) { 60 },120,50,3).single())
        val width=120;val height=180;val gray=IntArray(width*height) { 220 }
        for(top in listOf(10,50,90,130))for(y in top..top+7)for(x in 10..110)gray[y*width+x]=10
        assertArrayEquals(intArrayOf(0,0,width,height),PrintedTitleLines.boxes(gray,width,height,3).single())
    }
}
