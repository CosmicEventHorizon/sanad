package com.sanad.app.infrastructure.ocr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class HandwritingFieldMatcherTest {
    @Test fun `curved baseline retains words crossing search boundary`() {
        val field=AnchoredFieldRegion("reason",box(50f,50f,100f,20f),floatArrayOf(0f,0f,5f,1f))
        val words=listOf(box(90f,50f,40f,20f),box(150f,60f,40f,20f),box(210f,68f,40f,20f))
        val result=HandwritingFieldMatcher.match(listOf(field),words).getValue("reason")
        assertEquals(160f,result.width,.001f)
    }
    @Test fun `blood pressure pair may span both component cells`() {
        val field=AnchoredFieldRegion("systolic_bp_mmhg",box(50f,50f,100f,20f),floatArrayOf(0f,0f,1f,1f),allowPressurePair=true)
        val pair=box(75f,50f,240f,20f)
        assertEquals(pair,HandwritingFieldMatcher.match(listOf(field),listOf(pair))[field.fieldId])
    }
    @Test
    fun `label entirely beside a blank field is not assigned`() {
        val field = AnchoredFieldRegion("name", box(50f, 50f, 100f, 20f), floatArrayOf(0f, 0f, 3f, 1f))
        assertFalse(HandwritingFieldMatcher.match(listOf(field), listOf(box(-12f, 50f, 10f, 18f))).containsKey("name"))
    }

    @Test
    fun `word straddling a field boundary remains eligible`() {
        val field = AnchoredFieldRegion("name", box(50f, 50f, 100f, 20f), floatArrayOf(0f, 0f, 3f, 1f))
        assertEquals(1, HandwritingFieldMatcher.match(listOf(field), listOf(box(-2f, 50f, 12f, 18f))).size)
    }

    @Test
    fun `tall short word keeps the printed field reading direction`() {
        val field = AnchoredFieldRegion("name", box(50f, 50f, 100f, 20f), floatArrayOf(0f, 0f, 3f, 1f))
        val writing = box(150f, 50f, 30f, 8f, (Math.PI / 2).toFloat())
        val normalized = HandwritingFieldMatcher.match(listOf(field), listOf(writing)).getValue("name")
        assertEquals(8f, normalized.width, 0.001f)
        assertEquals(30f, normalized.height, 0.001f)
        assertEquals(0f, normalized.angle, 0.001f)
    }

    @Test
    fun `vertical digit bounds use the rotated geometry`() {
        val bounds = box(40f, 50f, 30f, 5f, (Math.PI / 2).toFloat()).axisAlignedBounds()
        assertEquals(37.5f, bounds[0], 0.001f)
        assertEquals(42.5f, bounds[2], 0.001f)
        assertEquals(35f, bounds[1], 0.001f)
        assertEquals(65f, bounds[3], 0.001f)
    }

    @Test
    fun `an extra word in Province cannot fill an empty Region`() {
        val anchor = box(50f, 50f, 100f, 20f)
        val fields = listOf(
            AnchoredFieldRegion("region", anchor, floatArrayOf(0f, 0f, 3f, 1f)),
            AnchoredFieldRegion("province", anchor, floatArrayOf(3.5f, 0f, 7f, 1f)),
        )
        val matches = HandwritingFieldMatcher.match(fields, listOf(box(400f, 50f, 40f, 20f), box(520f, 50f, 60f, 20f)))
        assertFalse(matches.containsKey("region"))
        val province = matches.getValue("province")
        assertEquals(380f, province.centerX - province.width / 2f, 0.001f)
        assertEquals(550f, province.centerX + province.width / 2f, 0.001f)
    }

    @Test
    fun `separate word detections form one complete handwriting crop`() {
        val field = AnchoredFieldRegion("name", box(50f, 50f, 100f, 20f), floatArrayOf(0f, 0f, 3f, 1f))
        val left = box(100f, 50f, 70f, 18f)
        val right = box(200f, 50f, 80f, 20f)
        val merged = HandwritingFieldMatcher.match(listOf(field), listOf(left, right)).getValue("name")
        assertEquals(65f, merged.centerX - merged.width / 2f, 0.001f)
        assertEquals(240f, merged.centerX + merged.width / 2f, 0.001f)
    }

    @Test
    fun `printed rule and label outside the field cannot join handwriting`() {
        val field = AnchoredFieldRegion("name", box(50f, 50f, 100f, 20f), floatArrayOf(0f, 0f, 3f, 1f))
        val word = box(160f, 50f, 80f, 20f)
        val label = box(-20f, 50f, 30f, 18f)
        val rule = box(150f, 59f, 280f, 2f)
        assertEquals(word, HandwritingFieldMatcher.match(listOf(field), listOf(word, label, rule))["name"])
    }

    @Test
    fun `a word assigned to another field is not merged`() {
        val anchor = box(50f, 50f, 100f, 20f)
        val fields = listOf(
            AnchoredFieldRegion("name", anchor, floatArrayOf(0f, 0f, 3f, 1f)),
            AnchoredFieldRegion("other", anchor, floatArrayOf(3f, 0f, 5f, 1f)),
        )
        val first = box(200f, 50f, 80f, 20f)
        val second = box(330f, 50f, 40f, 20f)
        val matches = HandwritingFieldMatcher.match(fields, listOf(first, second))
        assertEquals(first, matches["name"])
        assertEquals(second, matches["other"])
    }

    @Test
    fun `matches detected handwriting to nearby anchored fields one to one`() {
        val firstAnchor = box(100f, 100f, 40f, 12f)
        val secondAnchor = box(100f, 180f, 40f, 12f)
        val fields = listOf(
            AnchoredFieldRegion("region", firstAnchor, floatArrayOf(1f, -0.5f, 5f, 1.5f)),
            AnchoredFieldRegion("province", secondAnchor, floatArrayOf(1f, -0.5f, 5f, 1.5f)),
        )
        val firstHandwriting = box(190f, 100f, 120f, 18f, confidence = 0.91f)
        val secondHandwriting = box(185f, 180f, 110f, 18f, confidence = 0.88f)

        val matches = HandwritingFieldMatcher.match(fields, listOf(secondHandwriting, firstHandwriting))

        assertEquals(firstHandwriting, matches["region"])
        assertEquals(secondHandwriting, matches["province"])
    }

    @Test
    fun `rejects handwriting outside the label relative search region`() {
        val fields = listOf(
            AnchoredFieldRegion("region", box(100f, 100f, 40f, 12f), floatArrayOf(1f, -0.5f, 5f, 1.5f)),
        )

        val matches = HandwritingFieldMatcher.match(fields, listOf(box(100f, 300f, 120f, 18f)))

        assertFalse(matches.containsKey("region"))
    }

    @Test
    fun `nearby printed option cannot imply handwriting in Other note area`() {
        val field = AnchoredFieldRegion("type", box(100f, 100f, 40f, 12f),
            floatArrayOf(2f, 1f, 6f, 3f), requireCenterInside = true)
        val nearbyOption = box(140f, 118f, 22f, 12f)
        val note = box(220f, 118f, 60f, 12f)

        assertFalse(HandwritingFieldMatcher.match(listOf(field), listOf(nearbyOption)).containsKey("type"))
        assertEquals(note, HandwritingFieldMatcher.match(listOf(field), listOf(nearbyOption, note))["type"])
    }

    @Test
    fun `a large camera artifact cannot consume a single line field`() {
        val field = AnchoredFieldRegion("region", box(100f, 100f, 40f, 12f), floatArrayOf(1f, -0.5f, 5f, 1.5f))
        val artifact = box(190f, 100f, 350f, 150f, confidence = 0.99f)
        val writing = box(190f, 100f, 120f, 18f, confidence = 0.75f)

        assertFalse(HandwritingFieldMatcher.match(listOf(field), listOf(artifact)).containsKey("region"))
        assertEquals(writing, HandwritingFieldMatcher.match(listOf(field), listOf(artifact, writing))["region"])
    }

    private fun box(
        centerX: Float,
        centerY: Float,
        width: Float,
        height: Float,
        angle: Float = 0f,
        confidence: Float = 0.9f,
    ) = OrientedBox(centerX, centerY, width, height, angle, confidence)
}
