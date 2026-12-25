package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test
import kotlin.math.*

class SparseLabelGeometryTest {
    private fun reference(id:Int,x:Float,y:Float)=OrientedBox(x,y,100f,25f,0f,1f,id)
    private fun photo(box:OrientedBox,angle:Float=.18f,scale:Float=1.4f)=box.copy(
        centerX=scale*(box.centerX*cos(angle)-box.centerY*sin(angle))+120,
        centerY=scale*(box.centerX*sin(angle)+box.centerY*cos(angle))-310,
        width=box.width*scale,height=box.height*scale,angle=angle,confidence=.95f)

    @Test fun twoVisibleLabelsRecoverAMissingPositionAndRotation() {
        val references=listOf(reference(0,200f,200f),reference(1,900f,900f),reference(2,500f,1400f)).associateBy { it.classId }
        val fit=checkNotNull(SparseLabelGeometry.estimate(references,references.filterKeys { it!=2 }.mapValues { photo(it.value) }))
        val expected=references.getValue(2);val restored=SparseLabelGeometry.transform(photo(expected),fit.inverse)
        assertEquals(expected.centerX,restored.centerX,.01f);assertEquals(expected.centerY,restored.centerY,.01f)
        assertEquals(expected.width,restored.width,.01f);assertEquals(0f,restored.angle,.001f)
        assertTrue(fit.confidence<.6f)
    }
    @Test fun oneVisibleLabelProvidesOnlyLowConfidenceLocalExtrapolation() {
        val reference=reference(2,400f,800f)
        val fit=checkNotNull(SparseLabelGeometry.estimate(mapOf(2 to reference),mapOf(2 to photo(reference))))
        assertEquals(setOf(2),fit.inlierIds);assertEquals(.2f,fit.confidence,0f)
        val restored=SparseLabelGeometry.transform(photo(reference),fit.inverse)
        assertEquals(reference.centerY,restored.centerY,.01f)
    }
    @Test fun aMisplacedHighConfidenceLabelCannotDragTheConsensus() {
        val references=(0..5).associateWith { reference(it,150f+it%2*600,200f+it/2*650) }
        val observed=references.mapValues { photo(it.value) }.toMutableMap()
        observed[0]=observed.getValue(0).copy(centerX=2000f,centerY=2100f,confidence=.99f)
        val fit=checkNotNull(SparseLabelGeometry.estimate(references,observed))
        assertEquals((1..5).toSet(),fit.inlierIds)
        val restored=SparseLabelGeometry.transform(photo(references.getValue(0)),fit.inverse)
        assertEquals(150f,restored.centerX,.01f);assertEquals(200f,restored.centerY,.01f)
    }
    @Test fun noEvidenceOrMalformedBoxesCannotGenerateALayout() {
        val reference=reference(0,100f,200f)
        assertNull(SparseLabelGeometry.estimate(mapOf(0 to reference),emptyMap()))
        assertNull(SparseLabelGeometry.estimate(mapOf(0 to reference),mapOf(0 to reference.copy(width=0f))))
        assertNull(SparseLabelGeometry.estimate(mapOf(0 to reference),mapOf(0 to reference.copy(confidence=.1f))))
    }
}
