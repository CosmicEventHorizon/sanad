package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test

class PageWarpCanvasTest {
    @Test fun identityKeepsCanonicalCoordinatesAndSize() {
        val fit=checkNotNull(PageWarpCanvas.fit(doubleArrayOf(1.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0),1654,2339))
        assertEquals(1654,fit.width);assertEquals(2339,fit.height);assertEquals(0f,fit.offsetX);assertEquals(0f,fit.offsetY)
    }
    @Test fun projectiveDriftCannotDiscardTheVisibleFooter() {
        // A general portrait warp with lower-edge drift, not a fitted expected answer.
        val h=doubleArrayOf(.70,-.04,35.0,-.05,.68,-12.0,-.00005,-.000065,1.0)
        val fit=checkNotNull(PageWarpCanvas.fit(h,2172,2896))
        assertTrue(fit.height>2339)
        for((x,y) in listOf(0.0 to 0.0,2171.0 to 0.0,2171.0 to 2895.0,0.0 to 2895.0)) {
            val m=fit.matrix;val z=m[6]*x+m[7]*y+m[8]
            val xx=(m[0]*x+m[1]*y+m[2])/z;val yy=(m[3]*x+m[4]*y+m[5])/z
            assertTrue(xx>=0 && xx<=fit.width-1);assertTrue(yy>=0 && yy<=fit.height-1)
        }
        assertTrue(fit.offsetY>0)
        // A template reference point receives exactly the same translation.
        assertEquals(h[2]+fit.offsetX,fit.matrix[2],1e-8)
        assertEquals(h[5]+fit.offsetY,fit.matrix[5],1e-8)
    }
    @Test fun unsafeHorizonAndOversizedWarpsUseTheExistingFallback() {
        assertNull(PageWarpCanvas.fit(doubleArrayOf(1.0,0.0,0.0,0.0,1.0,0.0,.01,0.0,-1.0),1000,1500))
        assertNull(PageWarpCanvas.fit(doubleArrayOf(50.0,0.0,0.0,0.0,50.0,0.0,0.0,0.0,1.0),1000,1500))
    }
}
