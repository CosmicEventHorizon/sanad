package com.sanad.app.infrastructure.ocr
import org.junit.Assert.assertEquals
import org.junit.Test
class OcrTextLinesTest {
    @Test fun separatesTwoFullLinesButKeepsAccentsWithTheirLine() {
        val rows=IntArray(90)
        for(y in 10..29) rows[y]=20
        for(y in 55..74) rows[y]=20
        assertEquals(2,OcrTextLines.ranges(rows,200).size)
        rows.fill(0)
        for(y in 20..45) rows[y]=20
        for(y in 15..17) rows[y]=3
        assertEquals(1,OcrTextLines.ranges(rows,200).size)
    }
}
