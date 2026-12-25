package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Matrix
import org.opencv.android.OpenCVLoader
import org.opencv.android.Utils
import org.opencv.calib3d.Calib3d
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfPoint
import org.opencv.core.MatOfPoint2f
import org.opencv.core.MatOfInt
import org.opencv.core.MatOfDMatch
import org.opencv.core.MatOfKeyPoint
import org.opencv.core.Point
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import org.opencv.features2d.DescriptorMatcher
import org.opencv.features2d.ORB
import org.opencv.features2d.SIFT
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.roundToInt

internal enum class StandardizationMode {
    PAGE_QUAD,
    TEMPLATE_HOMOGRAPHY,
    ANCHOR_HOMOGRAPHY,
    ANCHOR_SIMILARITY,
    DESKEW_ONLY,
}

internal data class StandardizedDocument(
    val bitmap: Bitmap,
    val mode: StandardizationMode,
    val confidence: Float,
    val canonicalOffsetX: Float = 0f,
    val canonicalOffsetY: Float = 0f,
    val sourceTransform: DoubleArray? = null,
)

internal data class AnchorRegistrationPoint(
    val sourceX: Float,
    val sourceY: Float,
    val targetX: Float,
    val targetY: Float,
)

/**
 * Canonicalizes camera and gallery images before form inference. It always returns a usable image:
 * page corners are preferred, detected form anchors handle clipped/zoomed pages, and deskew is the
 * final fallback. Illumination normalization is deliberately luminance-only so ink colour survives.
 */
internal class DocumentStandardizer {
    private val nativeMatrices = ThreadLocal<MutableList<Mat>?>()

    private fun <T : Mat> T.owned(): T = also {
        checkNotNull(nativeMatrices.get()) { "OpenCV allocation outside a standardization stage" }.add(it)
    }

    private inline fun <T> nativeStage(block: () -> T): T {
        val previous = nativeMatrices.get()
        val allocated = mutableListOf<Mat>()
        nativeMatrices.set(allocated)
        return try { block() } finally {
            allocated.asReversed().forEach(Mat::release)
            nativeMatrices.set(previous)
        }
    }

    init {
        check(OpenCVLoader.initLocal()) { "Unable to initialize OpenCV" }
    }

    fun standardizeInitial(source: Bitmap): StandardizedDocument = nativeStage {
        val rgba = source.toRgbaMat()
        val quad = detectPageQuad(rgba)
        val geometric = if (quad != null) {
            warpPerspective(rgba, quad, canonicalCorners())
        } else {
            deskew(rgba)
        }
        val output = normalizeIllumination(geometric)
        return StandardizedDocument(
            bitmap = output.toBitmap(),
            mode = if (quad != null) StandardizationMode.PAGE_QUAD else StandardizationMode.DESKEW_ONLY,
            confidence = if (quad != null) quadConfidence(quad, source.width, source.height) else 0.20f,
        )
    }

    fun standardizeForAnchors(source: Bitmap): StandardizedDocument = nativeStage {
        StandardizedDocument(normalizeIllumination(source.toRgbaMat()).toBitmap(),StandardizationMode.DESKEW_ONLY,.25f)
    }

    fun registerFromAnchors(source: Bitmap, points: List<AnchorRegistrationPoint>, requireCoverage: Boolean = false): StandardizedDocument? = nativeStage {
        if (points.size < 2) return null
        if (points.size >= 4 && nonCollinear(points)) {
            val from = MatOfPoint2f(*points.map { Point(it.sourceX.toDouble(), it.sourceY.toDouble()) }.toTypedArray()).owned()
            val to = MatOfPoint2f(*points.map { Point(it.targetX.toDouble(), it.targetY.toDouble()) }.toTypedArray()).owned()
            val mask=Mat().owned()
            val homography = Calib3d.findHomography(from, to, Calib3d.RANSAC, 5.0, mask).owned()
            if (!homography.empty()) {
                val kept=points.indices.filter { mask.get(it,0)?.firstOrNull()==1.0 }.map(points::get)
                val covered=kept.size>=max(8f,points.size*0.4f).toInt() &&
                    kept.maxOf { it.targetX }-kept.minOf { it.targetX }>1654*.2 &&
                    kept.maxOf { it.targetY }-kept.minOf { it.targetY }>2339*.3
                val fit=PageWarpCanvas.fit(homography.values(),source.width,source.height)
                if(fit!=null && (!requireCoverage || covered)) {
                    return StandardizedDocument(normalizeIllumination(renderPreserving(source,fit)).toBitmap(),
                        StandardizationMode.ANCHOR_HOMOGRAPHY,(.45f+kept.size*.07f).coerceAtMost(.90f),
                        fit.offsetX,fit.offsetY,fit.matrix)
                }
            }
        }
        if(requireCoverage)return null

        val first = points[0]
        val second = points.maxBy { hypot(it.sourceX - first.sourceX, it.sourceY - first.sourceY) }
        if (hypot(second.sourceX - first.sourceX, second.sourceY - first.sourceY) < 8f) return null
        val sourcePoints = floatArrayOf(first.sourceX, first.sourceY, second.sourceX, second.sourceY)
        val targetPoints = floatArrayOf(first.targetX, first.targetY, second.targetX, second.targetY)
        val matrix = Matrix()
        if (!matrix.setPolyToPoly(sourcePoints, 0, targetPoints, 0, 2)) return null
        val values=FloatArray(9).also(matrix::getValues)
        val fit=PageWarpCanvas.fit(DoubleArray(9) { values[it].toDouble() },source.width,source.height) ?: return null
        val output=renderPreserving(source,fit).toBitmap()
        return StandardizedDocument(
            normalizeIllumination(output.toRgbaMat()).toBitmap(),
            StandardizationMode.ANCHOR_SIMILARITY,
            0.38f,
            fit.offsetX,fit.offsetY,fit.matrix,
        )
    }

    fun registerFromSparseLabels(source: Bitmap,references:Map<Int,OrientedBox>,observed:Map<Int,OrientedBox>):StandardizedDocument? = nativeStage {
        val labels=SparseLabelGeometry.estimate(references,observed) ?: return null
        val fit=PageWarpCanvas.fit(labels.inverse,source.width,source.height) ?: return null
        StandardizedDocument(normalizeIllumination(renderPreserving(source,fit)).toBitmap(),
            StandardizationMode.ANCHOR_SIMILARITY,labels.confidence,fit.offsetX,fit.offsetY,fit.matrix)
    }

    private fun estimateTemplateHomography(source: Bitmap, canonicalTemplate: Bitmap, useSift: Boolean = false, featureBlur: Double = 0.0): Pair<Mat, Int>? {
        val sourceScale = minOf(1.0, TEMPLATE_MAX_SIDE / max(source.width, source.height).toDouble())
        val templateScale = minOf(
            1.0,
            TEMPLATE_MAX_SIDE / max(canonicalTemplate.width, canonicalTemplate.height).toDouble(),
        )
        val sourceGray = source.scaledGrayMat(sourceScale)
        val templateGray = canonicalTemplate.scaledGrayMat(templateScale)
        if (featureBlur > 0.0) {
            Imgproc.GaussianBlur(sourceGray, sourceGray, Size(0.0, 0.0), featureBlur)
            Imgproc.GaussianBlur(templateGray, templateGray, Size(0.0, 0.0), featureBlur)
        }
        val detector = if (useSift) SIFT.create(7000, 3, 0.025)
            else ORB.create(7000, 1.2f, 8, 19, 0, 2, ORB.HARRIS_SCORE, 31, 10)
        val sourceKeys = MatOfKeyPoint().owned()
        val templateKeys = MatOfKeyPoint().owned()
        val sourceDescriptors = Mat().owned()
        val templateDescriptors = Mat().owned()
        detector.detectAndCompute(sourceGray, Mat().owned(), sourceKeys, sourceDescriptors)
        detector.detectAndCompute(templateGray, Mat().owned(), templateKeys, templateDescriptors)
        detector.clear()
        if (sourceDescriptors.empty() || templateDescriptors.empty()) return null

        val candidates = mutableListOf<MatOfDMatch>()
        DescriptorMatcher.create(if (useSift) DescriptorMatcher.BRUTEFORCE else DescriptorMatcher.BRUTEFORCE_HAMMING)
            .knnMatch(sourceDescriptors, templateDescriptors, candidates, 2)
        candidates.forEach { it.owned() }
        val matches = candidates.mapNotNull { pair ->
            val values = pair.toArray()
            values.getOrNull(0)?.takeIf { first ->
                val second = values.getOrNull(1) ?: return@takeIf false
                first.distance < (if (useSift) 0.7f else TEMPLATE_RATIO_TEST) * second.distance
            }
        }
        if (matches.size < if (useSift) 50 else MIN_TEMPLATE_INLIERS) return null
        val sourceKeyArray = sourceKeys.toArray()
        val templateKeyArray = templateKeys.toArray()
        val from = MatOfPoint2f(*matches.map { match ->
            sourceKeyArray[match.queryIdx].pt.let { Point(it.x / sourceScale, it.y / sourceScale) }
        }.toTypedArray()).owned()
        val to = MatOfPoint2f(*matches.map { match ->
            templateKeyArray[match.trainIdx].pt.let { Point(it.x / templateScale, it.y / templateScale) }
        }.toTypedArray()).owned()
        val inlierMask = Mat().owned()
        val homography = Calib3d.findHomography(from, to, Calib3d.RANSAC, if (useSift) 3.0 else 5.0, inlierMask).owned()
        if (homography.empty()) return null
        val inliers = Core.countNonZero(inlierMask)
        if (inliers < (if (useSift) 50 else MIN_TEMPLATE_INLIERS) || inliers < matches.size * MIN_TEMPLATE_INLIER_RATIO) return null
        if (useSift) {
            val mask = ByteArray(matches.size)
            inlierMask.get(0, 0, mask)
            val selected = matches.mapIndexedNotNull { index, match ->
                if (mask[index].toInt() == 0) null else templateKeyArray[match.trainIdx].pt.let {
                    Point(it.x / templateScale, it.y / templateScale)
                }
            }
            if (selected.maxOf { it.x } - selected.minOf { it.x } < CANONICAL_WIDTH * 0.3 ||
                selected.maxOf { it.y } - selected.minOf { it.y } < CANONICAL_HEIGHT * 0.25) return null
            val selectedMat = MatOfPoint(*selected.toTypedArray()).owned()
            val hull = MatOfInt().owned()
            Imgproc.convexHull(selectedMat, hull)
            val hullPoints = MatOfPoint(*hull.toArray().map { selected[it] }.toTypedArray()).owned()
            if (Imgproc.contourArea(hullPoints) < CANONICAL_WIDTH.toDouble() * CANONICAL_HEIGHT * 0.06) return null
        }
        return homography to inliers
    }

    fun registerFromTemplate(source: Bitmap, canonicalTemplate: Bitmap, allowRotationRetry: Boolean = true, featureBlur: Double = 0.0): StandardizedDocument? = nativeStage {
        val canonical=registerTemplateCanonical(source,canonicalTemplate,allowRotationRetry,featureBlur) ?: return null
        val fit=PageWarpCanvas.fit(checkNotNull(canonical.sourceTransform),source.width,source.height)
        if(fit==null) { canonical.bitmap.recycle();return null }
        canonical.bitmap.recycle()
        return canonical.copy(bitmap=normalizeIllumination(renderPreserving(source,fit)).toBitmap(),
            canonicalOffsetX=fit.offsetX,canonicalOffsetY=fit.offsetY,sourceTransform=fit.matrix)
    }

    private fun Mat.values() = DoubleArray(9).also { get(0,0,it) }

    private fun renderPreserving(source: Bitmap, fit: PageWarpCanvas.Fit): Mat {
        val transform=Mat(3,3,CvType.CV_64F).owned().also { it.put(0,0,*fit.matrix) }
        return Mat().owned().also {
            Imgproc.warpPerspective(source.toRgbaMat(),it,transform,Size(fit.width.toDouble(),fit.height.toDouble()),
                Imgproc.INTER_LINEAR,Core.BORDER_CONSTANT,Scalar(255.0,255.0,255.0,255.0))
        }
    }

    private fun registerTemplateCanonical(source: Bitmap, canonicalTemplate: Bitmap, allowRotationRetry: Boolean = true, featureBlur: Double = 0.0): StandardizedDocument? = nativeStage {
        val coarse = estimateTemplateHomography(source, canonicalTemplate, featureBlur = featureBlur)
        if (coarse == null) {
            if (!allowRotationRetry) return null
            return retryTemplateOrientations(source, canonicalTemplate)
        }
        var homography = coarse.first
        var inliers = coarse.second
        val input = source.toRgbaMat()
        val registered = Mat().owned()
        Imgproc.warpPerspective(
            input,
            registered,
            homography,
            Size(CANONICAL_WIDTH.toDouble(), CANONICAL_HEIGHT.toDouble()),
            Imgproc.INTER_LINEAR,
            Core.BORDER_CONSTANT,
            Scalar(255.0, 255.0, 255.0, 255.0),
        )
        val coarseBitmap = normalizeIllumination(registered).toBitmap()
        val fine = try {
            estimateTemplateHomography(coarseBitmap, canonicalTemplate)
        } finally {
            coarseBitmap.recycle()
        }
        if (fine != null && fine.second >= maxOf(30, inliers)) {
            val corners = canonicalCorners()
            val fromCorners = MatOfPoint2f(*corners).owned()
            val movedCorners = MatOfPoint2f().owned()
            Core.perspectiveTransform(fromCorners, movedCorners, fine.first)
            val moved = movedCorners.toArray()
            if (moved.size == corners.size && moved.indices.all { index ->
                    val distance = hypot(moved[index].x - corners[index].x, moved[index].y - corners[index].y)
                    distance.isFinite() && distance < 150.0
                }) {
                val composed = Mat().owned()
                Core.gemm(fine.first, homography, 1.0, Mat().owned(), 0.0, composed)
                homography = composed
                inliers = fine.second
                Imgproc.warpPerspective(
                    input, registered, homography,
                    Size(CANONICAL_WIDTH.toDouble(), CANONICAL_HEIGHT.toDouble()),
                    Imgproc.INTER_LINEAR, Core.BORDER_CONSTANT, Scalar(255.0, 255.0, 255.0, 255.0),
                )
            }
        }
        // Screen-grid interference can concentrate ORB matches on the header.
        // Only a SIFT fit spanning printed content may correct the remaining drift.
        val alignedBitmap = normalizeIllumination(registered).toBitmap()
        val robust = try {
            estimateTemplateHomography(alignedBitmap, canonicalTemplate, useSift = true)
        } finally {
            alignedBitmap.recycle()
        }
        if (robust != null) {
            val corners = canonicalCorners()
            val movedMat = MatOfPoint2f().owned()
            Core.perspectiveTransform(MatOfPoint2f(*corners).owned(), movedMat, robust.first)
            val moved = movedMat.toArray()
            val polygon = MatOfPoint(*moved).owned()
            val area = Imgproc.contourArea(polygon, true) / (CANONICAL_WIDTH.toDouble() * CANONICAL_HEIGHT)
            if (moved.size == corners.size && Imgproc.isContourConvex(polygon) && area > 0.4 && area < 2.5 &&
                moved.indices.all { index ->
                    val distance = hypot(moved[index].x - corners[index].x, moved[index].y - corners[index].y)
                    distance.isFinite() && distance < CANONICAL_HEIGHT * 0.4
                }) {
                val composed = Mat().owned()
                Core.gemm(robust.first, homography, 1.0, Mat().owned(), 0.0, composed)
                val candidate = Mat().owned()
                Imgproc.warpPerspective(
                    input, candidate, composed,
                    Size(CANONICAL_WIDTH.toDouble(), CANONICAL_HEIGHT.toDouble()),
                    Imgproc.INTER_LINEAR, Core.BORDER_CONSTANT, Scalar(255.0, 255.0, 255.0, 255.0),
                )
                val reference = canonicalTemplate.toRgbaMat()
                if (templateAlignmentScore(candidate, reference) > templateAlignmentScore(registered, reference) + 0.003) {
                    homography = composed
                    inliers = robust.second
                    candidate.copyTo(registered)
                }
            }
        }
        val result = StandardizedDocument(
            normalizeIllumination(registered).toBitmap(),
            StandardizationMode.TEMPLATE_HOMOGRAPHY,
            (0.55f + inliers.coerceAtMost(400) / 1000f).coerceAtMost(0.95f),
            sourceTransform=homography.values(),
        )
        if (allowRotationRetry && templateAlignmentScore(result.bitmap.toRgbaMat(), canonicalTemplate.toRgbaMat()) < 0.30) {
            return retryTemplateOrientations(source, canonicalTemplate, result)
        }
        return result
    }

    private fun retryTemplateOrientations(source: Bitmap, template: Bitmap, initial: StandardizedDocument? = null): StandardizedDocument? {
        val input = source.toRgbaMat()
        val reference = template.toRgbaMat()
        var best = initial
        var bestScore = initial?.let { templateAlignmentScore(it.bitmap.toRgbaMat(), reference) } ?: Double.NEGATIVE_INFINITY
        for (rotation in listOf(Core.ROTATE_90_COUNTERCLOCKWISE, Core.ROTATE_180, Core.ROTATE_90_CLOCKWISE)) {
            val rotated = Mat().owned()
            Core.rotate(input, rotated, rotation)
            val bitmap = rotated.toBitmap()
            val raw = try { registerTemplateCanonical(bitmap, template, allowRotationRetry = false) }
                finally { bitmap.recycle() }
            val rotationMatrix=when(rotation) {
                Core.ROTATE_90_COUNTERCLOCKWISE -> doubleArrayOf(0.0,1.0,0.0,-1.0,0.0,source.width-1.0,0.0,0.0,1.0)
                Core.ROTATE_180 -> doubleArrayOf(-1.0,0.0,source.width-1.0,0.0,-1.0,source.height-1.0,0.0,0.0,1.0)
                else -> doubleArrayOf(0.0,-1.0,source.height-1.0,1.0,0.0,0.0,0.0,0.0,1.0)
            }
            val candidate=raw?.copy(sourceTransform=PageWarpCanvas.multiply(checkNotNull(raw.sourceTransform),rotationMatrix))
            if (candidate != null) {
                val score = templateAlignmentScore(candidate.bitmap.toRgbaMat(), reference)
                if (score > bestScore) {
                    best?.bitmap?.recycle()
                    best = candidate
                    bestScore = score
                } else candidate.bitmap.recycle()
            }
        }
        val smoothed = registerTemplateCanonical(source, template, allowRotationRetry = false, featureBlur = 0.6)
        if (smoothed != null) {
            val score = templateAlignmentScore(smoothed.bitmap.toRgbaMat(), reference)
            if (score > bestScore) {
                best?.bitmap?.recycle()
                best = smoothed
            } else smoothed.bitmap.recycle()
        }
        return best
    }

    private fun templateAlignmentScore(source: Mat, template: Mat): Double {
        fun detail(image: Mat): Mat {
            val small = Mat().owned()
            Imgproc.resize(image, small, Size(827.0, 1170.0), 0.0, 0.0, Imgproc.INTER_AREA)
            val gray = Mat().owned()
            Imgproc.cvtColor(small, gray, Imgproc.COLOR_RGBA2GRAY)
            gray.convertTo(gray, CvType.CV_32F)
            val sharp = Mat().owned()
            val broad = Mat().owned()
            Imgproc.GaussianBlur(gray, sharp, Size(3.0, 3.0), 0.65)
            Imgproc.GaussianBlur(gray, broad, Size(), 3.0)
            return Mat().owned().also { Core.subtract(sharp, broad, it) }
        }
        val first = detail(source)
        val second = detail(template)
        val denominator = kotlin.math.sqrt(first.dot(first) * second.dot(second)).coerceAtLeast(1e-8)
        return first.dot(second) / denominator
    }

    private fun detectPageQuad(rgba: Mat): Array<Point>? {
        val scale = minOf(1.0, DETECTION_MAX_SIDE / max(rgba.cols(), rgba.rows()).toDouble())
        val small = Mat().owned()
        Imgproc.resize(rgba, small, Size(), scale, scale, Imgproc.INTER_AREA)
        val gray = Mat().owned()
        Imgproc.cvtColor(small, gray, Imgproc.COLOR_RGBA2GRAY)
        Imgproc.GaussianBlur(gray, gray, Size(5.0, 5.0), 0.0)
        val edges = Mat().owned()
        Imgproc.Canny(gray, edges, 45.0, 135.0)
        val kernel = Imgproc.getStructuringElement(Imgproc.MORPH_RECT, Size(9.0, 9.0)).owned()
        Imgproc.morphologyEx(edges, edges, Imgproc.MORPH_CLOSE, kernel)
        val contours = mutableListOf<MatOfPoint>()
        Imgproc.findContours(edges, contours, Mat().owned(), Imgproc.RETR_LIST, Imgproc.CHAIN_APPROX_SIMPLE)
        contours.forEach { it.owned() }
        val imageArea = small.cols().toDouble() * small.rows()
        val best = contours.asSequence()
            .sortedByDescending(Imgproc::contourArea)
            .mapNotNull { contour ->
                if (Imgproc.contourArea(contour) < imageArea * MIN_PAGE_AREA) return@mapNotNull null
                val curve = MatOfPoint2f(*contour.toArray()).owned()
                val polygon = MatOfPoint2f().owned()
                Imgproc.approxPolyDP(curve, polygon, Imgproc.arcLength(curve, true) * 0.025, true)
                val points = polygon.toArray()
                if (points.size != 4 || !Imgproc.isContourConvex(MatOfPoint(*points).owned()) ||
                    !hasPaperBoundary(small, orderCorners(points))) null else points
            }
            .firstOrNull() ?: return null
        return orderCorners(best).map { Point(it.x / scale, it.y / scale) }.toTypedArray()
    }

    /** A printed table has edges, but paper on both sides. Never crop to that table. */
    private fun hasPaperBoundary(image: Mat, corners: List<Point>): Boolean {
        var contrastingSides = 0
        for (side in 0..3) {
            val a = corners[side]; val b = corners[(side+1)%4]
            val length = hypot(b.x-a.x, b.y-a.y).coerceAtLeast(1.0)
            val nx = -(b.y-a.y)/length; val ny = (b.x-a.x)/length
            val contrasts = mutableListOf<Double>()
            for (sample in 2..18) {
                val t = sample/20.0; val x = a.x+(b.x-a.x)*t; val y = a.y+(b.y-a.y)*t
                val inside = DoubleArray(3); val outside = DoubleArray(3)
                var count = 0
                for (offset in 7..13) {
                    val ix=(x+nx*offset).roundToInt(); val iy=(y+ny*offset).roundToInt()
                    val ox=(x-nx*offset).roundToInt(); val oy=(y-ny*offset).roundToInt()
                    if (ix !in 0 until image.cols() || ox !in 0 until image.cols() ||
                        iy !in 0 until image.rows() || oy !in 0 until image.rows()) continue
                    val p=image.get(iy,ix); val q=image.get(oy,ox)
                    for (c in 0..2) { inside[c]+=p[c]; outside[c]+=q[c] }; count++
                }
                if (count > 0) contrasts.add((0..2).sumOf { abs(inside[it]-outside[it])/count }/3.0)
            }
            if (contrasts.size >= 8 && contrasts.sorted()[contrasts.size/2] >= 18.0) contrastingSides++
        }
        return contrastingSides >= 2
    }

    private fun deskew(rgba: Mat): Mat {
        val gray = Mat().owned()
        Imgproc.cvtColor(rgba, gray, Imgproc.COLOR_RGBA2GRAY)
        val edges = Mat().owned()
        Imgproc.Canny(gray, edges, 50.0, 150.0)
        val lines = Mat().owned()
        Imgproc.HoughLinesP(edges, lines, 1.0, Math.PI / 180.0, 100, rgba.cols() * 0.20, 20.0)
        val angles = buildList {
            for (row in 0 until lines.rows()) {
                val line = lines.get(row, 0) ?: continue
                val angle = Math.toDegrees(atan2(line[3] - line[1], line[2] - line[0]))
                if (abs(angle) <= 20.0) add(angle)
            }
        }.sorted()
        if (angles.isEmpty()) return rgba
        val angle = angles[angles.size / 2]
        if (abs(angle) < 0.35) return rgba
        val rotation = Imgproc.getRotationMatrix2D(Point(rgba.cols() / 2.0, rgba.rows() / 2.0), angle, 1.0).owned()
        val values=DoubleArray(6).also { rotation.get(0,0,it) }
        val corners=listOf(0.0 to 0.0,rgba.cols()-1.0 to 0.0,rgba.cols()-1.0 to rgba.rows()-1.0,0.0 to rgba.rows()-1.0)
            .map { (x,y) -> values[0]*x+values[1]*y+values[2] to values[3]*x+values[4]*y+values[5] }
        val left=kotlin.math.floor(corners.minOf { it.first });val top=kotlin.math.floor(corners.minOf { it.second })
        val width=kotlin.math.ceil(corners.maxOf { it.first })-left+1
        val height=kotlin.math.ceil(corners.maxOf { it.second })-top+1
        val scale=minOf(1.0,4096.0/maxOf(width,height),kotlin.math.sqrt(8_000_000.0/(width*height)))
        values[2]-=left;values[5]-=top
        for(i in values.indices)values[i]*=scale
        rotation.put(0,0,*values)
        return Mat().owned().also {
            Imgproc.warpAffine(
                rgba,
                it,
                rotation,
                Size(kotlin.math.ceil(width*scale),kotlin.math.ceil(height*scale)),
                Imgproc.INTER_LINEAR,
                Core.BORDER_CONSTANT,
                Scalar(255.0, 255.0, 255.0, 255.0),
            )
        }
    }

    private fun normalizeIllumination(rgba: Mat): Mat {
        val rgb = Mat().owned()
        Imgproc.cvtColor(rgba, rgb, Imgproc.COLOR_RGBA2RGB)
        val lab = Mat().owned()
        Imgproc.cvtColor(rgb, lab, Imgproc.COLOR_RGB2Lab)
        val channels = mutableListOf<Mat>()
        Core.split(lab, channels)
        channels.forEach { it.owned() }
        val luminance = channels[0]
        val backgroundScale = minOf(1.0, BACKGROUND_MAX_SIDE / max(luminance.cols(), luminance.rows()).toDouble())
        val small = Mat().owned()
        Imgproc.resize(luminance, small, Size(), backgroundScale, backgroundScale, Imgproc.INTER_AREA)
        val sigma = maxOf(9.0, minOf(small.cols(), small.rows()) / 14.0)
        val backgroundSmall = Mat().owned()
        Imgproc.GaussianBlur(small, backgroundSmall, Size(), sigma, sigma)
        val background = Mat().owned()
        Imgproc.resize(backgroundSmall, background, luminance.size(), 0.0, 0.0, Imgproc.INTER_LINEAR)
        val corrected = Mat().owned()
        Core.divide(luminance, background, corrected, 238.0, CvType.CV_8U)
        val clahe = Imgproc.createCLAHE(1.35, Size(8.0, 8.0))
        clahe.apply(corrected, corrected)
        clahe.collectGarbage()
        clahe.clear()
        channels[0] = corrected
        Core.merge(channels, lab)
        Imgproc.cvtColor(lab, rgb, Imgproc.COLOR_Lab2RGB)
        return Mat().owned().also { Imgproc.cvtColor(rgb, it, Imgproc.COLOR_RGB2RGBA) }
    }

    private fun warpPerspective(source: Mat, from: Array<Point>, to: Array<Point>): Mat {
        val transform = Imgproc.getPerspectiveTransform(MatOfPoint2f(*from).owned(), MatOfPoint2f(*to).owned()).owned()
        return Mat().owned().also {
            Imgproc.warpPerspective(
                source,
                it,
                transform,
                Size(CANONICAL_WIDTH.toDouble(), CANONICAL_HEIGHT.toDouble()),
                Imgproc.INTER_LINEAR,
                Core.BORDER_CONSTANT,
                Scalar(255.0, 255.0, 255.0, 255.0),
            )
        }
    }

    private fun canonicalCorners() = arrayOf(
        Point(0.0, 0.0),
        Point((CANONICAL_WIDTH - 1).toDouble(), 0.0),
        Point((CANONICAL_WIDTH - 1).toDouble(), (CANONICAL_HEIGHT - 1).toDouble()),
        Point(0.0, (CANONICAL_HEIGHT - 1).toDouble()),
    )

    private fun orderCorners(points: Array<Point>): List<Point> {
        val topLeft = points.minBy { it.x + it.y }
        val bottomRight = points.maxBy { it.x + it.y }
        val topRight = points.maxBy { it.x - it.y }
        val bottomLeft = points.minBy { it.x - it.y }
        return listOf(topLeft, topRight, bottomRight, bottomLeft)
    }

    private fun quadConfidence(points: Array<Point>, width: Int, height: Int): Float {
        val area = abs(Imgproc.contourArea(MatOfPoint(*points).owned())) / (width.toDouble() * height)
        return (0.45 + area * 0.5).toFloat().coerceIn(0.45f, 0.95f)
    }

    private fun nonCollinear(points: List<AnchorRegistrationPoint>): Boolean {
        val first = points[0]
        val second = points.maxBy { hypot(it.sourceX - first.sourceX, it.sourceY - first.sourceY) }
        return points.any { point ->
            abs(
                (second.sourceX - first.sourceX) * (point.sourceY - first.sourceY) -
                    (second.sourceY - first.sourceY) * (point.sourceX - first.sourceX),
            ) > 100f
        }
    }

    private fun Mat.toBitmap(): Bitmap = Bitmap.createBitmap(cols(), rows(), Bitmap.Config.ARGB_8888).also {
        Utils.matToBitmap(this, it)
    }

    private fun Bitmap.toRgbaMat(): Mat = Mat(height, width, CvType.CV_8UC4).owned().also { Utils.bitmapToMat(this, it) }

    private fun Bitmap.scaledGrayMat(scale: Double): Mat {
        val rgba = toRgbaMat()
        val scaled = Mat().owned()
        Imgproc.resize(rgba, scaled, Size(), scale, scale, Imgproc.INTER_AREA)
        return Mat().owned().also { Imgproc.cvtColor(scaled, it, Imgproc.COLOR_RGBA2GRAY) }
    }

    private companion object {
        const val CANONICAL_WIDTH = 1654
        const val CANONICAL_HEIGHT = 2339
        const val DETECTION_MAX_SIDE = 1280.0
        const val BACKGROUND_MAX_SIDE = 640.0
        const val TEMPLATE_MAX_SIDE = 1800.0
        const val MIN_PAGE_AREA = 0.22
        const val MIN_TEMPLATE_INLIERS = 18
        const val MIN_TEMPLATE_INLIER_RATIO = 0.28
        const val TEMPLATE_RATIO_TEST = 0.74f
    }
}
