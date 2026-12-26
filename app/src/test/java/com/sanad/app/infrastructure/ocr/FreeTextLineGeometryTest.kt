package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test

class FreeTextLineGeometryTest {
    private fun box(x:Float,y:Float,w:Float=15f,h:Float=25f,angle:Float=0f)=OrientedBox(x,y,w,h,angle,.8f)

    @Test fun shiftedFieldStillRetainsTheBeginningOfTheObservedLine() {
        val field=box(523f,228f,556f,43f)
        val line=box(468f,198f,358f,57f,.086f)
        val strokes=listOf(box(275f,171f,25f,45f),box(340f,185f),box(410f,195f),box(560f,215f))
        assertEquals(setOf(0,1,2,3),FreeTextLineGeometry.select(strokes,field,line,emptyList(),setOf(2,3)))
    }
    @Test fun compatibleWordsCanContinuePastTheNominalFieldEdge() {
        val field=box(100f,100f,100f,25f);val line=box(100f,100f,80f,25f)
        val strokes=listOf(box(75f,100f),box(135f,100f),box(185f,102f))
        assertEquals(setOf(0,1,2),FreeTextLineGeometry.select(strokes,field,line,emptyList(),setOf(0)))
    }
    @Test fun anotherFieldsWordCannotJoinTheLine() {
        val field=box(100f,100f,100f,25f);val other=box(210f,100f,80f,30f)
        val strokes=listOf(box(90f,100f),box(130f,100f),box(200f,100f))
        assertEquals(setOf(0,1),FreeTextLineGeometry.select(strokes,field,field,listOf(field,other),setOf(0)))
    }
    @Test fun writingOnTheNextLineIsExcluded() {
        val field=box(100f,100f,180f,25f)
        val strokes=listOf(box(80f,100f),box(120f,102f),box(100f,150f))
        assertEquals(setOf(0,1),FreeTextLineGeometry.select(strokes,field,field,emptyList(),setOf(0)))
    }
    @Test fun distantAnnotationDoesNotJoinAcrossAnEmptyGap() {
        val field=box(100f,100f,80f,25f)
        val strokes=listOf(box(80f,100f),box(120f,100f),box(350f,100f))
        assertEquals(setOf(0,1),FreeTextLineGeometry.select(strokes,field,field,emptyList(),setOf(0)))
    }
    @Test fun isolatedPaperEdgeCannotBecomeASecondLineSeed() {
        val field=box(523f,228f,556f,43f)
        val line=box(468f,198f,358f,57f,.086f)
        val strokes=listOf(box(17f,205f,15f,14f),box(275f,171f,25f,45f),box(410f,195f),box(560f,215f))
        assertEquals(setOf(1,2,3),FreeTextLineGeometry.select(strokes,field,line,emptyList(),setOf(0,2,3)))
    }
    @Test fun noWitnessAndNoOwnedStrokesCannotInventALine() {
        val field=box(100f,100f,180f,25f)
        assertTrue(FreeTextLineGeometry.select(listOf(box(100f,100f)),field,null,emptyList(),emptySet()).isEmpty())
    }
    @Test fun aLargeBackgroundComponentIsNotAWord() {
        val field=box(100f,100f,180f,25f)
        val strokes=listOf(box(80f,100f),box(150f,100f,100f,150f))
        assertEquals(setOf(0),FreeTextLineGeometry.select(strokes,field,field,emptyList(),setOf(0)))
    }
    @Test fun boundaryChecksFollowTheRotatedSearchAxes() {
        val search=box(100f,100f,100f,40f,(Math.PI/2).toFloat())
        assertTrue(FreeTextLineGeometry.touchesBoundary(box(100f,149f,10f,10f),search))
        assertFalse(FreeTextLineGeometry.touchesBoundary(box(100f,100f,10f,10f),search))
    }
    @Test fun expansionCannotAddTheContentsOfAnAdjacentField() {
        val field=box(100f,100f,150f,30f);val other=box(100f,145f,150f,30f)
        assertFalse(FreeTextLineGeometry.safeExtension(box(100f,100f,80f,25f),box(100f,120f,100f,70f),field,listOf(field,other)))
        assertTrue(FreeTextLineGeometry.safeExtension(box(100f,100f,80f,25f),box(100f,100f,140f,25f),field,listOf(field,other)))
    }
}
