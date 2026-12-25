package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import org.opencv.android.OpenCVLoader
import org.opencv.android.Utils
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfPoint2f
import org.opencv.core.Point
import org.opencv.core.Rect
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/** Source-pixel line rectification matching robust_crop_processing.straighten_crop. */
internal object OcrCropPreprocessor {
    private class MatScope : AutoCloseable {
        private val matrices = mutableListOf<Mat>()
        fun <T : Mat> keep(value: T): T = value.also { matrices.add(it) }
        fun mat(): Mat = keep(Mat())
        override fun close() = matrices.asReversed().forEach(Mat::release)
    }

    fun prepare(source: Bitmap, height: Int, width: Int, stretch: Boolean, deskew: Boolean, protectCenter: Double = 0.0, horizontalScale: Double = 1.0, paddingValue: Float = 0f): FloatArray {
        check(OpenCVLoader.initLocal()) { "Unable to initialize OCR crop processing" }
        MatScope().use { scope ->
            val rgba = scope.mat()
            Utils.bitmapToMat(source, rgba)
            val bgr = scope.mat()
            Imgproc.cvtColor(rgba, bgr, Imgproc.COLOR_RGBA2BGR)
            val sampled=if(horizontalScale==1.0)bgr else scope.mat().also {
                Imgproc.resize(bgr,it,Size(kotlin.math.round(bgr.cols()*horizontalScale),bgr.rows().toDouble()),0.0,0.0,Imgproc.INTER_CUBIC)
            }
            val crop = if (deskew) straighten(sampled, scope, protectCenter) else sampled
            val resizedWidth = if (stretch) width else min(width, ceil(height * crop.cols().toDouble() / crop.rows()).toInt()).coerceAtLeast(1)
            val resized = scope.mat()
            Imgproc.resize(crop, resized, Size(resizedWidth.toDouble(), height.toDouble()), 0.0, 0.0, Imgproc.INTER_LINEAR)
            val bytes = ByteArray(height * resizedWidth * 3)
            resized.get(0, 0, bytes)
            val plane = height * width
            val pixels = FloatArray(plane * 3) { paddingValue }
            for (y in 0 until height) {
                for (x in 0 until resizedWidth) {
                    val sourceIndex = (y * resizedWidth + x) * 3
                    val target = y * width + x
                    for (channel in 0..2) {
                        pixels[channel * plane + target] = (bytes[sourceIndex + channel].toInt() and 255) / 127.5f - 1f
                    }
                }
            }
            return pixels
        }
    }

    private fun blueMask(image: Mat, scope: MatScope): Mat {
        val bytes = ByteArray(image.rows() * image.cols() * 3)
        image.get(0, 0, bytes)
        val mask = ByteArray(image.rows() * image.cols())
        for (index in mask.indices) {
            val blue = bytes[index * 3].toInt() and 255
            val green = bytes[index * 3 + 1].toInt() and 255
            val red = bytes[index * 3 + 2].toInt() and 255
            if (blue - red > 22 && blue - green > 9 && red < 195) mask[index] = 255.toByte()
        }
        return scope.keep(Mat(image.rows(), image.cols(), CvType.CV_8UC1)).also { it.put(0, 0, mask) }
    }

    private fun normalizeIllumination(image: Mat, scope: MatScope): Mat {
        val lab = scope.mat()
        Imgproc.cvtColor(image, lab, Imgproc.COLOR_BGR2Lab)
        val channels = mutableListOf<Mat>()
        Core.split(lab, channels)
        channels.forEach { scope.keep(it) }
        val background = scope.mat()
        Imgproc.GaussianBlur(channels[0], background, Size(0.0, 0.0), max(6.0, image.rows() / 3.0))
        Core.max(background, Scalar(1.0), background)
        val normalized = scope.mat()
        Core.divide(channels[0], background, normalized, 240.0)
        channels[0] = normalized
        val merged = scope.mat()
        Core.merge(channels, merged)
        return scope.mat().also { Imgproc.cvtColor(merged, it, Imgproc.COLOR_Lab2BGR) }
    }

    private fun rotateExpanded(image: Mat, angle: Double, scope: MatScope): Mat {
        val width = image.cols()
        val height = image.rows()
        val matrix = scope.keep(Imgproc.getRotationMatrix2D(Point(width / 2.0, height / 2.0), angle, 1.0))
        val radians = Math.toRadians(angle)
        val cosine = abs(cos(radians))
        val sine = abs(sin(radians))
        val newWidth = ceil(width * cosine + height * sine).toInt()
        val newHeight = ceil(height * cosine + width * sine).toInt()
        matrix.put(0, 2, matrix.get(0, 2)[0] + (newWidth - width) / 2.0)
        matrix.put(1, 2, matrix.get(1, 2)[0] + (newHeight - height) / 2.0)
        return scope.mat().also {
            Imgproc.warpAffine(image, it, matrix, Size(newWidth.toDouble(), newHeight.toDouble()), Imgproc.INTER_LINEAR, Core.BORDER_CONSTANT, Scalar(255.0, 255.0, 255.0))
        }
    }

    private fun straighten(image: Mat, scope: MatScope, protectCenter: Double): Mat {
        val width = image.cols()
        val height = image.rows()
        if (width < 32 || height < 10) return image
        val gray = scope.mat()
        Imgproc.cvtColor(image, gray, Imgproc.COLOR_BGR2GRAY)
        val edges = scope.mat()
        Imgproc.Canny(gray, edges, 40.0, 120.0)
        val lines = scope.mat()
        Imgproc.HoughLinesP(edges, lines, 1.0, Math.PI / 180.0, 25, max(25.0, width * .25), 15.0)
        var weightedAngle = 0.0
        var totalWeight = 0.0
        for (index in 0 until lines.rows()) {
            val line = lines.get(index, 0) ?: continue
            val dx = line[2] - line[0]
            val dy = line[3] - line[1]
            val angle = Math.toDegrees(atan2(dy, dx))
            if (abs(angle) <= 15.0) {
                val weight = hypot(dx, dy)
                weightedAngle += angle * weight
                totalWeight += weight
            }
        }
        val angle: Double
        if (totalWeight > 0) {
            angle = weightedAngle / totalWeight
        } else {
            val mask = blueMask(image, scope)
            val bytes = ByteArray(width * height)
            mask.get(0, 0, bytes)
            val points = mutableListOf<Point>()
            var minX = width
            var maxX = 0
            for (index in bytes.indices) {
                if (bytes[index].toInt() != 0) {
                    val x = index % width
                    points.add(Point(x.toDouble(), (index / width).toDouble()))
                    minX = min(minX, x)
                    maxX = max(maxX, x)
                }
            }
            if (points.size < 20 || maxX - minX < width * .15) return image
            val rectangle = Imgproc.minAreaRect(scope.keep(MatOfPoint2f(*points.toTypedArray())))
            val corners = Array(4) { Point() }
            rectangle.points(corners)
            var longest = -1.0
            var candidate = 0.0
            for (index in corners.indices) {
                val next = corners[(index + 1) % corners.size]
                val dx = next.x - corners[index].x
                val dy = next.y - corners[index].y
                val length = hypot(dx, dy)
                if (length > longest) {
                    longest = length
                    candidate = Math.toDegrees(atan2(dy, dx))
                }
            }
            angle = ((candidate + 90.0) % 180.0 + 180.0) % 180.0 - 90.0
            if (abs(angle) > 15.0) return image
        }
        val straight = if (abs(angle) > .25) rotateExpanded(image, angle, scope) else image
        var ink = blueMask(straight, scope)
        val printedLines = scope.mat()
        val kernel = scope.keep(Mat.ones(1, max(25, straight.cols() / 3), CvType.CV_8UC1))
        val inverse = scope.mat()
        Imgproc.morphologyEx(ink, printedLines, Imgproc.MORPH_OPEN, kernel)
        Core.bitwise_not(printedLines, inverse)
        Core.bitwise_and(ink, inverse, ink)
        if (Core.countNonZero(ink) < 20) {
            val normalized = normalizeIllumination(straight, scope)
            val light = scope.mat()
            Imgproc.cvtColor(normalized, light, Imgproc.COLOR_BGR2GRAY)
            ink = scope.mat()
            Core.compare(light, Scalar(150.0), ink, Core.CMP_LT)
            Imgproc.morphologyEx(ink, printedLines, Imgproc.MORPH_OPEN, kernel)
            Core.bitwise_not(printedLines, inverse)
            Core.bitwise_and(ink, inverse, ink)
        }
        val maskBytes = ByteArray(ink.rows() * ink.cols())
        ink.get(0, 0, maskBytes)
        val rows = mutableListOf<Int>()
        for (y in 0 until ink.rows()) {
            var count = 0
            for (x in 0 until ink.cols()) if (maskBytes[y * ink.cols() + x].toInt() != 0) count++
            if (count > max(1.0, straight.cols() * .001)) rows.add(y)
        }
        if (rows.size < 3) return straight
        val top = rows.first()
        val bottom = rows.last() + 1
        if (bottom - top < max(6.0, straight.rows() * .1)) return straight
        val pad = max(4, Math.rint((bottom - top) * .45).toInt())
        var start = max(0, top - pad)
        var end = min(straight.rows(), bottom + pad)
        if (protectCenter > 0.0) {
            val radians = Math.toRadians(if (abs(angle) > .25) angle else 0.0)
            val radius = abs(sin(radians)) * width / 2.0 + abs(cos(radians)) * height * protectCenter / 2.0
            start = min(start, max(0, floor(straight.rows() / 2.0 - radius).toInt()))
            end = max(end, min(straight.rows(), ceil(straight.rows() / 2.0 + radius).toInt()))
        }
        return scope.keep(straight.submat(Rect(0, start, straight.cols(), end - start)))
    }
}
