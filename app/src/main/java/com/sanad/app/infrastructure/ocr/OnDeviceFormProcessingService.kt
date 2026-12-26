package com.sanad.app.infrastructure.ocr

import com.sanad.runtime.OtaAssets
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.model.FormProcessingResult
import com.sanad.app.domain.service.IFormProcessingService
import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONObject
import java.nio.FloatBuffer
import java.text.Normalizer
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/**
 * Offline form pipeline. A form-specific YOLO OBB locates printed labels and a shared YOLO OBB
 * independently locates handwriting. Label-relative regions are used only to assign handwriting
 * detections to fields; the routed OCR reader receives the detected handwriting crop.
 * Checkbox fields remain label-relative and use their configured lightweight classifier.
 */
class OnDeviceFormProcessingService(
    private val context: Context,
) : IFormProcessingService, AutoCloseable {
    private val environment by lazy { OrtEnvironment.getEnvironment() }
    private val sessions = mutableMapOf<String, OrtSession>()
    private val sessionLoader = AssetOnnxSessionLoader(context, environment)
    private val handwritingRecognizerDelegate = lazy { OnDeviceDayOneRecognizer(context, environment) }
    private val handwritingRecognizer by handwritingRecognizerDelegate
    private val fastRecognizerDelegate = lazy { OnDevicePpOcrRecognizer(context, environment) }
    private val fastRecognizer by fastRecognizerDelegate
    private var activeFastDirectory: String? = null
    private val documentStandardizer by lazy { DocumentStandardizer() }
    private val processingMutex = Mutex()
    private var diagnosticDirectory: java.io.File? = null
    private var geometryDiagnostic="{}"
    fun getGeometryDiagnostic():String=geometryDiagnostic

    /** Explicit diagnostic opt-in; ordinary scans never write intermediate images. */
    fun setDiagnosticDirectory(path: String) {
        val target=java.io.File(path).canonicalFile
        val cache=context.cacheDir.canonicalFile
        require(target!=cache && target.toPath().startsWith(cache.toPath()))
        if(target.exists())check(target.deleteRecursively())
        check(target.mkdirs());diagnosticDirectory=target
    }
    private fun diagnosticCrop(bitmap: Bitmap,kind: String,key: String) {
        val root=diagnosticDirectory ?: return
        val directory=java.io.File(root,kind).apply { mkdirs() }
        val safe=key.replace(Regex("[^A-Za-z0-9_.-]"),"_")
        java.io.File(directory,"$safe.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG,100,it) }
    }

    override suspend fun process(imageUri: String, formType: String): List<RecognizedField> =
        processWithEvidence(imageUri,formType).fields

    override suspend fun processWithEvidence(imageUri: String, formType: String): FormProcessingResult =
        withContext(Dispatchers.Default) {
            processingMutex.withLock {
            var stageStarted=android.os.SystemClock.elapsedRealtime()
            fun mark(stage: String) {
                val now=android.os.SystemClock.elapsedRealtime()
                android.util.Log.i("SanadPipeline","$formType $stage ${now-stageStarted}ms")
                stageStarted=now
            }
            try {
            val configuration = loadConfiguration(formType)
            val rawData=RawRecordData(formType,com.sanad.runtime.OtaStore(java.io.File(context.filesDir,"ota")).active()?.release)
            val original = openBitmap(imageUri)
            val decoded = OnDeviceDocumentOrientation(context, environment).correct(original)
            if (decoded !== original) original.recycle()
            mark("decode_orientation")
            // Registration uses visible printed content even when page borders
            // are clipped; contours are a fallback for unmatched photographs.
            val template = OtaAssets(context).open(configuration.registrationTemplatePath).use(BitmapFactory::decodeStream)
            val classCount = configuration.anchors.maxOf { it.classId } + 1
            val bootstrap=runObbModel(decoded,configuration.anchorDetector,classCount)
                .filter { it.confidence>=.5f }.groupBy(OrientedBox::classId)
                .mapValues { (_,boxes)->boxes.maxBy(OrientedBox::confidence) }
            val reference=configuration.anchors.associateBy(Anchor::classId)
            val bootstrapPoints=bootstrap.mapNotNull { (id,box)->reference[id]?.canonicalAnchor?.let { c->
                AnchorRegistrationPoint(box.centerX,box.centerY,(c[0]+c[2])*.5f*CANONICAL_WIDTH,(c[1]+c[3])*.5f*CANONICAL_HEIGHT)
            } }
            var initial = try {
                (if(bootstrapPoints.size>=max(8,(classCount*.4f).toInt())) documentStandardizer.registerFromAnchors(decoded,bootstrapPoints,requireCoverage=true) else null)
                    ?: documentStandardizer.registerFromTemplate(decoded, template)
                    ?: documentStandardizer.standardizeForAnchors(decoded)
            } finally {
                template.recycle()
            }
            if (decoded !== initial.bitmap) decoded.recycle()
            var source = initial.bitmap
            mark("standardization")
            var anchors = runObbModel(source, configuration.anchorDetector, classCount)
                .groupBy(OrientedBox::classId)
                .mapValues { (_, detections) -> detections.maxBy(OrientedBox::confidence) }
            if (initial.mode == StandardizationMode.DESKEW_ONLY && anchors.isNotEmpty()) {
                val references=configuration.anchors.mapNotNull { a->a.canonicalAnchor?.let { c->
                    a.classId to OrientedBox((c[0]+c[2])*.5f*CANONICAL_WIDTH,(c[1]+c[3])*.5f*CANONICAL_HEIGHT,
                        (c[2]-c[0])*CANONICAL_WIDTH,(c[3]-c[1])*CANONICAL_HEIGHT,0f,1f,a.classId)
                } }.toMap()
                documentStandardizer.registerFromSparseLabels(source,references,anchors)?.let { registered ->
                    // The fit supplies an exact transform for existing observations.
                    // Do not discard them because a second detector pass missed one.
                    anchors=anchors.mapValues { (_,box)->SparseLabelGeometry.transform(box,checkNotNull(registered.sourceTransform)) }
                    if(source!==registered.bitmap)source.recycle()
                    source=registered.bitmap;initial=registered
                }
            }
            // Anchor registration is complete; retain boxes, release model weights.
            sessions.remove(configuration.anchorDetector.modelPath)?.close()
            val observedAnchors = anchors
            val canonicalRegistered=initial.mode in setOf(StandardizationMode.TEMPLATE_HOMOGRAPHY,StandardizationMode.ANCHOR_HOMOGRAPHY,StandardizationMode.ANCHOR_SIMILARITY)
            if (canonicalRegistered) {
                anchors = anchors.toMutableMap().apply {
                    configuration.anchors.forEach { anchor ->
                        val canonical = anchor.canonicalAnchor
                        if (!containsKey(anchor.classId) && canonical != null) {
                            // Registration establishes field geometry even when
                            // its printed label is outside a zoomed photograph.
                            // Recognition still consumes the actual crop pixels.
                            put(anchor.classId, OrientedBox(
                                centerX = (canonical[0] + canonical[2]) * 0.5f * CANONICAL_WIDTH + initial.canonicalOffsetX,
                                centerY = (canonical[1] + canonical[3]) * 0.5f * CANONICAL_HEIGHT + initial.canonicalOffsetY,
                                width = (canonical[2] - canonical[0]) * CANONICAL_WIDTH,
                                height = (canonical[3] - canonical[1]) * CANONICAL_HEIGHT,
                                angle = 0f,
                                confidence = initial.confidence * 0.65f,
                                classId = anchor.classId,
                            ))
                        }
                    }
                }
                anchors = canonicalAnchorGeometry(anchors, configuration.anchors, observedAnchors,initial.canonicalOffsetX,initial.canonicalOffsetY)
            }
            mark("labels")
            // Detection is independent of registration; uncertain page geometry
            // must not hide useful observed checkbox/cell boundaries.
            val structureObservations=configuration.structureDetector?.let { detector->
                try { runObbModel(source,detector,2) } finally { sessions.remove(detector.modelPath)?.close() }
            }.orEmpty()
            val structureGeometry=if(configuration.structureLayoutPath!=null) {
                val references=configuration.anchors.mapNotNull { a->a.canonicalAnchor?.let { c->a.classId to OrientedBox(
                    (c[0]+c[2])*827f+initial.canonicalOffsetX,(c[1]+c[3])*1169.5f+initial.canonicalOffsetY,
                    (c[2]-c[0])*1654f,(c[3]-c[1])*2339f,0f,1f,a.classId)
                } }.toMap()
                StructureGeometry(OtaAssets(context).readJson(configuration.structureLayoutPath),structureObservations,references,observedAnchors,
                    initial.canonicalOffsetX,initial.canonicalOffsetY,if(initial.mode==StandardizationMode.ANCHOR_SIMILARITY)initial.confidence else 1f)
            } else null
            if(structureGeometry?.hasEvidence==true) {
                anchors=anchors.toMutableMap().apply {
                    configuration.anchors.forEach { anchor ->
                        if(!containsKey(anchor.classId))anchor.canonicalAnchor?.let { canonical->
                            put(anchor.classId,structureGeometry.anchor(canonical).copy(classId=anchor.classId))
                        }
                    }
                }
            }
            geometryDiagnostic=JSONObject().put("mode",initial.mode.name).put("registration_confidence",initial.confidence)
                .put("observed_labels",observedAnchors.size).put("inferred_labels",anchors.size-observedAnchors.size)
                .put("outline_detector_ran",configuration.structureDetector!=null).put("outlines",structureObservations.size)
                .put("observed_checkboxes",structureObservations.count { it.classId==0 }).put("observed_cells",structureObservations.count { it.classId==1 })
                .put("table_geometry",structureGeometry?.diagnostic() ?: JSONObject.NULL).toString()
            fun locate(anchor:Anchor,relative:FloatArray,checkbox:Boolean=false,expandForInk:Boolean=false):StructureGeometry.Located? {
                anchor.canonicalAnchor?.let { canonical->structureGeometry?.let { return it.region(canonical,relative,checkbox,expandForInk) } }
                val observed=observedAnchors[anchor.classId] ?: return null
                val match=OutlineEvidence.locate(observed,relative,structureObservations,checkbox) ?: return null
                return StructureGeometry.Located(match.box,match.confidence,if(checkbox)"observed_relative_checkbox" else "observed_relative_cell")
            }
            mark("structure")
            fun textCrop(anchor: Anchor): FloatArray {
                if(!anchor.fieldId.endsWith("systolic_bp_mmhg") && !anchor.fieldId.endsWith("diastolic_bp_mmhg"))return anchor.crop
                val prefix=anchor.fieldId.substringBeforeLast('.',"").let { if(it.isEmpty())"" else "$it." }
                val partners=configuration.anchors.filter { it.classId==anchor.classId && it.fieldId in setOf(prefix+"systolic_bp_mmhg",prefix+"diastolic_bp_mmhg") }.map(Anchor::crop)
                if(partners.isEmpty())return anchor.crop
                return floatArrayOf(partners.minOf { it[0] },partners.minOf { it[1] },partners.maxOf { it[2] },partners.maxOf { it[3] })
            }
            val handwritingFields = configuration.anchors.flatMap { anchor ->
                val detectedAnchor = anchors[anchor.classId]
                if (detectedAnchor == null) emptyList() else buildList {
                    if (anchor.type in TEXT_FIELD_TYPES) {
                        val located=locate(anchor,textCrop(anchor))
                        add(AnchoredFieldRegion(anchor.fieldId, located?.box ?: detectedAnchor,if(located==null)anchor.crop else UNIT_CROP,
                            allowPressurePair = anchor.fieldId.endsWith("systolic_bp_mmhg") || anchor.fieldId.endsWith("diastolic_bp_mmhg"),
                            numeric = anchor.ocrRoute in setOf("numeric","date")))
                    }
                    anchor.options.firstOrNull(ChoiceOption::handwritingPresence)?.let { option ->
                        val located=locate(anchor,option.crop)
                        add(AnchoredFieldRegion(anchor.fieldId,located?.box ?: detectedAnchor,if(located==null)option.crop else UNIT_CROP,requireCenterInside=true))
                    }
                }
            }
            val checkboxRegions=configuration.anchors.flatMap { anchor->
                val rectangles=if(anchor.type=="boolean")listOf(anchor.crop) else anchor.options.filterNot(ChoiceOption::handwritingPresence).map(ChoiceOption::crop)
                // An unmatched square is evidence, not proof that nearby writing
                // is a checkbox mark. Require a field association before masking.
                rectangles.mapNotNull { locate(anchor,it,checkbox=true)?.box }
            }
            val handwriting = try {
                val detected = runObbModel(source, configuration.handwritingDetector, expectedClassCount = 1).filterNot { StructureGeometry.isCheckboxMark(it,checkboxRegions) }
                if (configuration.handwritingDetector.fieldRefinement && structureGeometry==null) {
                    refineMissingHandwriting(source, configuration.handwritingDetector, handwritingFields, detected)
                } else detected
            } finally {
                sessions.remove(configuration.handwritingDetector.modelPath)?.close()
            }
            val handwritingMatches = HandwritingFieldMatcher.match(handwritingFields, handwriting).toMutableMap()
            val singleLineFields=mutableSetOf<String>()
            diagnosticDirectory?.let { directory ->
                fun box(b:OrientedBox)=JSONObject().put("cx",b.centerX).put("cy",b.centerY).put("width",b.width)
                    .put("height",b.height).put("angle",b.angle).put("confidence",b.confidence)
                diagnosticCrop(source,"upstream","standardized")
                val regions=org.json.JSONArray()
                handwritingFields.forEach { field->
                    val anchor=configuration.anchors.first { it.fieldId==field.fieldId }
                    val search=anchor.canonicalAnchor?.let { structureGeometry?.region(it,textCrop(anchor),expandForInk=true)?.box } ?: field.anchor
                    regions.put(JSONObject().put("field",field.fieldId).put("strict",box(field.anchor)).put("search",box(search))
                        .put("neural",handwritingMatches[field.fieldId]?.let(::box) ?: JSONObject.NULL))
                }
                java.io.File(directory,"localization.json").writeText(JSONObject().put("fields",regions)
                    .put("handwriting",org.json.JSONArray(handwriting.map(::box)))
                    .put("labels",org.json.JSONArray(observedAnchors.values.map(::box))).toString())
            }
            if(structureGeometry!=null) {
                val neuralMatches=handwritingMatches.toMap()
                val eligible=configuration.anchors.filter { it.type in TEXT_FIELD_TYPES }.map(Anchor::fieldId).toSet()
                handwritingFields.filter { it.fieldId in eligible }.forEach { field->
                    val anchor=configuration.anchors.first { it.fieldId==field.fieldId }
                    val strict=anchor.canonicalAnchor?.let { structureGeometry.region(it,textCrop(anchor)) }
                    val witness=neuralMatches[field.fieldId]
                    val freeText=!field.numeric && strict?.method?.startsWith("indexed_")!=true && witness!=null && witness.confidence>=.3f &&
                        field.anchor.height<=max(70f,witness.height*2.2f)
                    var region=anchor.canonicalAnchor?.let { structureGeometry.region(it,textCrop(anchor),expandForInk=true).box } ?: field.anchor
                    var ink:OrientedBox?=null
                    for(attempt in 0..2) {
                        val crop=rectify(source,region,UNIT_CROP)
                        val found=try { StructureGeometry.coloredHandwriting(crop,region,field.anchor,handwritingFields.map { it.anchor },checkboxRegions,
                            neuralMatches[field.fieldId],observedAnchors.values.filter { it.confidence>=.5f },completeLine=freeText) } finally { crop.recycle() }
                        if(found!=null)ink=found
                        if(!freeText || found==null || !FreeTextLineGeometry.touchesBoundary(found,region))break
                        region=region.copy(width=region.width*1.5f,height=region.height*1.25f)
                    }
                    if(ink!=null)handwritingMatches[field.fieldId]=ink
                    if(freeText && ink!=null)singleLineFields+=field.fieldId
                }
            }
            handwritingMatches.entries.removeAll { (key,box)->
                val crop=rectifyDetection(source,box,configuration.handwritingCropPadding)
                try {
                    val anchor=configuration.anchors.firstOrNull { it.fieldId==key }
                    val cell=anchor?.let { locate(it,textCrop(it)) }
                    val tableCell=cell?.method?.startsWith("indexed_")==true
                    !InkPresence.hasInk(crop) || tableCell && !InkPresence.hasInteriorStroke(crop)
                } finally { crop.recycle() }
            }
            mark("handwriting_matching")
            geometryDiagnostic=JSONObject(geometryDiagnostic).put("single_line_fields",org.json.JSONArray(singleLineFields.toList())).toString()
            rawData.geometry(source.width,source.height,JSONObject(geometryDiagnostic),JSONObject().also { boxes ->
                handwritingMatches.forEach { (key,box)->boxes.put(key,JSONObject().put("center_x",box.centerX).put("center_y",box.centerY)
                    .put("width",box.width).put("height",box.height).put("angle",box.angle).put("padding",configuration.handwritingCropPadding)) }
            })
            val recognizedText = recognizeTextFields(source, configuration, handwritingMatches,rawData,singleLineFields)
            mark("ocr")
            val templateRegistered = canonicalRegistered
            val registered = if (templateRegistered) null else registerFormForCheckboxes(source, observedAnchors, configuration.anchors)
            try {
            configuration.anchors.filter { it.type != "geometry" }.map { anchor ->
                val detection = anchors[anchor.classId]
                val recognized = when {
                    detection == null -> RecognizedField(anchor.fieldId, "", 0f)
                    anchor.type == "printed" -> RecognizedField(anchor.fieldId, anchor.fixedValue, detection.confidence)
                    anchor.type == "boolean" -> {
                        val useRegistration = !templateRegistered && anchor.registeredChoice && registered != null
                        val located=locate(anchor,anchor.crop,checkbox=true)
                        val crop = if(located!=null)rectify(source,located.box,UNIT_CROP) else rectify(if (useRegistration) registered!!.bitmap else source,
                            if (useRegistration) registered!!.anchors.getValue(anchor.classId) else detection,anchor.crop)
                        val observable=CheckboxMarkEvidence.hasVisiblePixels(crop)
                        val probability = try {
                            diagnosticCrop(crop,"checkbox",anchor.fieldId)
                            checkboxProbability(configuration.checkboxClassifier, crop)
                        } finally {
                            crop.recycle()
                        }
                        rawData.checkbox(anchor.fieldId,null,probability,observable)
                        if(!observable)return@map RecognizedField(anchor.fieldId,"",0f)
                        val checked = probability >= configuration.checkboxClassifier.threshold
                        RecognizedField(
                            anchor.fieldId,
                            checked.toString(),
                            min(max(probability, 1f - probability),located?.witness ?: 1f),
                        )
                    }
                    anchor.type in setOf("single_choice", "multiple_choice") -> {
                        val handwritingOption = anchor.options.firstOrNull(ChoiceOption::handwritingPresence)
                            ?.takeIf { handwritingMatches.containsKey(anchor.fieldId) }
                        val checkboxOptions = anchor.options.filterNot(ChoiceOption::handwritingPresence)
                        val useRegistration = !templateRegistered && anchor.fieldId in REGISTERED_CHOICE_FIELDS && registered != null
                        val choiceSource = if (useRegistration) registered!!.bitmap else source
                        val choiceAnchor = if (useRegistration) registered!!.anchors.getValue(anchor.classId) else detection
                        val locations=checkboxOptions.associateWith { option->locate(anchor,option.crop,checkbox=true) }
                        val crops = if (handwritingOption != null && anchor.type == "single_choice") {
                            emptyMap()
                        } else checkboxOptions.associateWith { option ->
                            val location=locations[option]
                            if(location!=null)rectify(source,location.box,UNIT_CROP) else rectify(choiceSource,choiceAnchor,option.crop)
                        }
                        val scores = crops.mapValues { (option, crop) -> inkRatio(crop, option.trimBorder) }
                        val blueScores = crops.mapValues { (_, crop) -> blueInkRatio(crop) }
                        val fullScores = crops.mapValues { (_, crop) -> inkRatio(crop, trimBorder = false) }
                        val observable=crops.mapValues { (_,crop)->CheckboxMarkEvidence.hasVisiblePixels(crop) }
                        val checkboxProbabilities = crops.mapValues { (option, crop) ->
                            diagnosticCrop(crop,"checkbox",anchor.fieldId+"."+option.id)
                            val probability=checkboxProbability(configuration.checkboxClassifier, crop)
                            rawData.checkbox(anchor.fieldId,option.id,probability,observable.getValue(option))
                            if(observable.getValue(option))probability else 0f
                        }
                        crops.values.forEach(Bitmap::recycle)
                        val checked = if (anchor.type == "single_choice") {
                            checkboxProbabilities.maxByOrNull { it.value }
                                ?.takeIf { it.value >= configuration.checkboxClassifier.threshold }
                                ?.let { listOf(it.key) }
                                .orEmpty()
                        } else {
                            checkboxOptions.filter {
                                checkboxProbabilities.getOrDefault(it, 0f) >= configuration.checkboxClassifier.threshold
                            }
                        }
                        val selected = when {
                            handwritingOption == null -> checked
                            anchor.type == "single_choice" -> listOf(handwritingOption)
                            else -> checked + handwritingOption
                        }
                        val confidence = handwritingOption?.let {
                            handwritingMatches.getValue(anchor.fieldId).confidence
                        } ?: checkboxProbabilities.minOfOrNull { (option, probability) ->
                            max(probability,1f-probability)*(locations[option]?.witness ?: 1f)
                        } ?: 0f
                        RecognizedField(anchor.fieldId, selected.joinToString(",") { it.id },
                            if(observable.values.any { !it })0f else detection.confidence * confidence)
                    }
                    anchor.type in TEXT_FIELD_TYPES -> {
                        val handwritingDetection = handwritingMatches[anchor.fieldId]
                            ?: return@map RecognizedField(anchor.fieldId, "", 0f)
                        runCatching { recognizedText.getValue(anchor.fieldId) }
                            .fold(
                                onSuccess = {
                                    val parsed = parseOcr(anchor, it, configuration)
                                    val localizationConfidence = min(detection.confidence, handwritingDetection.confidence)
                                    RecognizedField(anchor.fieldId, parsed.text, localizationConfidence * parsed.confidence,it.unconstrainedText ?: it.text)
                                },
                                onFailure = { RecognizedField(anchor.fieldId, "", 0f) },
                            )
                    }
                    else -> RecognizedField(anchor.fieldId, "", detection.confidence * 0.25f)
                }
                recognized
            }.let { applyExplicitBloodPressure(it, recognizedText, configuration) }.let { captured ->
                val byKey = captured.associateBy { it.key }
                configuration.fields.map { field ->
                    // TODO(capture): unsupported geometry is documented in UnsupportedCapture.kt;
                    // never manufacture an OCR result or negative checkbox for these fields.
                    if (field.fixedValue != null) RecognizedField(field.key, field.fixedValue, 1f)
                    else byKey[field.key] ?: RecognizedField(field.key, "", 0f)
                }
            }.also { mark("checkboxes_values") }.let { fields->
                // Page uncertainty belongs to the whole scan. Preserve each
                // field's own evidence instead of lowering every field's score.
                FormProcessingResult(fields,initial.mode !in setOf(
                    StandardizationMode.TEMPLATE_HOMOGRAPHY,StandardizationMode.ANCHOR_HOMOGRAPHY),rawData.finish(fields))
            }
            } finally {
                registered?.bitmap?.takeIf { it !== source }?.recycle()
                source.recycle()
            }
            } finally {
                // Also release models after failures/cancellation. Keep only the
                // OrtEnvironment shared; the next request starts from a clean stage.
                close()
            }
            }
        }

    private fun loadConfiguration(formType: String): Configuration {
        require(SAFE_ID.matches(formType)) { "Invalid form type" }
        val spec = OtaAssets(context).readJson("forms/$formType/spec.json")
        val pipeline = spec.getJSONObject("pipeline")
        val detector = pipeline.getJSONObject("anchor_detection")
        val handwritingDetector = pipeline.getJSONObject("handwriting_detection")
        val checkbox = pipeline.getJSONObject("checkbox_recognition")
        val template = OtaAssets(context).readJson(spec.getString("template"))
        val fields = template.getJSONArray("sections").getJSONObject(0).getJSONArray("fields")
        val anchors = OtaAssets(context).readJson(spec.getString("anchors"))
            .getJSONArray("classes")
        return Configuration(
            formType = formType,
            fields = (0 until fields.length()).map { i -> fields.getJSONObject(i).let { f ->
                ExpectedField(f.getString("id"), if (f.has("fixed_value")) f.getString("fixed_value") else null)
            } },
            anchorDetector = detector.toDetectorConfiguration(),
            structureDetector = pipeline.optJSONObject("structure_detection")?.toDetectorConfiguration(),
            structureLayoutPath = pipeline.optJSONObject("structure_detection")?.optString("layout"),
            handwritingDetector = handwritingDetector.toDetectorConfiguration(),
            handwritingCropPadding = handwritingDetector.optDouble("crop_padding", 0.15).toFloat(),
            minimumInkRatio = checkbox.getDouble("minimum_ink_ratio").toFloat(),
            checkboxClassifier = OtaAssets(context).readJson(checkbox.getString("model")).toCheckboxLinearModel(),
            textModelDirectory = pipeline.getJSONObject("handwriting_recognition").getString("model_directory"),
            numericModelDirectory = pipeline.getJSONObject("numeric_recognition").getString("model_directory"),
            dateModelDirectory = pipeline.getJSONObject("date_recognition").getString("model_directory"),
            arabicModelDirectory = pipeline.getJSONObject("handwriting_recognition").getString("arabic_model_directory"),
            grammar = MobileGrammar(OtaAssets(context).readJson(spec.getString("grammar"))),
            registrationTemplatePath = spec.getString("registration_template"),
            anchors = (0 until anchors.length()).map { index ->
                val item = anchors.getJSONObject(index)
                val crop = item.getJSONArray("relative_crop")
                Anchor(
                    classId = item.getInt("class_id"),
                    fieldId = item.getString("field_id"),
                    type = item.getString("field_type"),
                    ocrRoute = item.optString("ocr_route", "auto"),
                    fixedValue = item.optString("fixed_value", ""),
                    sourceKey = item.optString("source_key", item.getString("field_id")),
                    registeredChoice = item.optString("registration_group") in REGISTERED_CHOICE_FIELDS,
                    crop = FloatArray(4) { crop.getDouble(it).toFloat() },
                    canonicalAnchor = item.optJSONArray("canonical_anchor")?.let { canonical ->
                        FloatArray(4) { canonical.getDouble(it).toFloat() }
                    },
                    options = item.optJSONArray("options")?.let { options ->
                        (0 until options.length()).map { optionIndex ->
                            val option = options.getJSONObject(optionIndex)
                            val optionCrop = option.getJSONArray("relative_crop")
                            ChoiceOption(
                                id = option.getString("id"),
                                crop = FloatArray(4) { optionCrop.getDouble(it).toFloat() },
                                threshold = if (option.has("ink_threshold")) option.getDouble("ink_threshold").toFloat() else null,
                                trimBorder = option.optBoolean("trim_border", true),
                                handwritingPresence = option.optBoolean("handwriting_presence", false),
                            )
                        }
                    }.orEmpty(),
                )
            },
        )
    }

    private fun parseOcr(anchor: Anchor, result: PpOcrResult, configuration: Configuration): PpOcrResult {
        var raw = result.text
        val pair = PRESSURE_PAIR.matchEntire(MobileGrammar.normalize(raw))
        if (pair != null && anchor.sourceKey.endsWith("bp_mmhg")) {
            val component = if (anchor.sourceKey.endsWith("systolic_bp_mmhg")) 1 else 2
            raw = pair.groupValues[component] + " " + pair.groupValues[3]
        }
        val parsed = configuration.grammar.parse(anchor.sourceKey, raw, result.confidence.toDouble())
        val value = parsed.opt("value")
        val text = when {
            value == null || value == JSONObject.NULL -> normalizeRecognizedText(result.text)
            value is Number -> java.math.BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
            else -> value.toString()
        }
        val confidence = if (parsed.getJSONArray("issues").length() == 0) result.confidence else minOf(.3f,result.confidence)
        return PpOcrResult(text, confidence)
    }

    private fun applyExplicitBloodPressure(fields: List<RecognizedField>, raw: Map<String,PpOcrResult>, configuration: Configuration): List<RecognizedField> {
        val updated = fields.associateBy { it.key }.toMutableMap()
        for (anchor in configuration.anchors) {
            if (!anchor.fieldId.endsWith("systolic_bp_mmhg") && !anchor.fieldId.endsWith("diastolic_bp_mmhg")) continue
            val result = raw[anchor.fieldId] ?: continue
            if (result.confidence <= .3f || PRESSURE_PAIR.matchEntire(MobileGrammar.normalize(result.text)) == null) continue
            val prefix = anchor.fieldId.substringBeforeLast('.', "").let { if (it.isEmpty()) "" else "$it." }
            val pair = listOf("systolic_bp_mmhg","diastolic_bp_mmhg").mapNotNull { suffix -> configuration.anchors.firstOrNull { it.fieldId == prefix+suffix } }
            if (pair.size != 2) continue
            val parsed = pair.associateWith { parseOcr(it,result,configuration) }
            if (parsed.values.any { it.confidence <= .3f }) continue
            if (parsed.any { (field,value) -> field.fieldId != anchor.fieldId && updated[field.fieldId]?.value?.let { it.isNotBlank() && it != value.text } == true }) continue
            val confidence = updated[anchor.fieldId]?.confidence ?: result.confidence
            parsed.forEach { (field,value) -> updated[field.fieldId] = RecognizedField(field.fieldId,value.text,minOf(confidence,value.confidence),result.unconstrainedText ?: result.text) }
        }
        return fields.map { updated.getValue(it.key) }
    }

    private fun recognizeTextFields(source: Bitmap, configuration: Configuration, matches: Map<String, OrientedBox>,rawData:RawRecordData,singleLineFields:Set<String>): Map<String, PpOcrResult> {
        val pressurePairCache=mutableMapOf<String,PpOcrResult?>()
        val fields = configuration.anchors.filter { it.type in TEXT_FIELD_TYPES && matches.containsKey(it.fieldId) }
        val routes = mutableMapOf<String, List<String>>()
        fields.forEach { field -> routes[field.fieldId] = OcrReaderRouting.routes(field.ocrRoute,"latin",0f) }
        var numericalScript = "latin"
        val results = mutableMapOf<String, PpOcrResult>()
        val scriptScores = mutableMapOf<String, MutableList<Float>>()
        val specialistRetries = mutableMapOf<String, Pair<String, String>>()
        val attempted = mutableSetOf<Pair<String,String>>()
        // A lone cross/minus is a pen mark, not a word in either language.
        fields.filter { it.ocrRoute=="auto" }.forEach { field->
            val crop=rectifyDetection(source,matches.getValue(field.fieldId),configuration.handwritingCropPadding)
            diagnosticCrop(crop,"ocr",field.fieldId)
            val mark=try { HandwrittenMarkReader.recognize(crop) } finally { crop.recycle() }
            if(mark!=null) { rawData.mark(field.fieldId,mark.text,mark.confidence);results[field.fieldId]=mark;routes[field.fieldId]=emptyList() }
        }
        // Batch by reader so even mixed-script forms load each large reader once.
        for ((route, directory) in listOf("latin" to configuration.textModelDirectory, "arabic" to configuration.arabicModelDirectory, "numeric" to configuration.numericModelDirectory, "date" to configuration.dateModelDirectory)) {
            if (route == "numeric") {
                // Actual text readings may inform digit recognition; they never override text routes.
                val readable = results.filter { (key,r)->routes[key]?.isNotEmpty()==true && r.confidence>=.5f && r.text.count(Char::isLetter)>=3 }.values
                val arabic = readable.sumOf { r->r.text.count { ArabicCtcDecoding.containsArabicLetters(it.toString()) } }
                val latin = readable.sumOf { r->r.text.count { it.isLetter() && !ArabicCtcDecoding.containsArabicLetters(it.toString()) } }
                numericalScript = if (arabic > latin) "arabic" else "latin"
            }
            fields.filter { route in routes.getValue(it.fieldId) && attempted.add(it.fieldId to route) }.forEach { field ->
                val crop = rectifyDetection(source, matches.getValue(field.fieldId), configuration.handwritingCropPadding)
                diagnosticCrop(crop,"ocr",field.fieldId)
                val reader = FormOcrConfig.reader(configuration.formType, route, directory, numericalScript)
                val result = try {
                    val candidate =
                    when (reader.engine) {
                        FormOcrConfig.Engine.DAYONE -> {
                            if (fastRecognizerDelegate.isInitialized()) fastRecognizer.close()
                            activeFastDirectory = null
                            readTextLines(crop, route,field.fieldId in singleLineFields) { pixels -> handwritingRecognizer.recognize(pixels, reader.directory,
                                rawReading={ text,score->rawData.ocr(field.fieldId,route,reader.directory,text,text,score,pixels.width,pixels.height) }) }
                        }
                        FormOcrConfig.Engine.PP_OCR -> {
                            if (handwritingRecognizerDelegate.isInitialized()) handwritingRecognizer.close()
                            if (activeFastDirectory != reader.directory) {
                                fastRecognizer.close()
                                activeFastDirectory = reader.directory
                            }
                            val alphabet=if(route in setOf("numeric","date"))configuration.grammar.ocrAlphabet(field.sourceKey) else null
                            fun readFast(pixels:Bitmap)=fastRecognizer.recognize(pixels,reader.directory,alphabet,{ text->
                                val issues=configuration.grammar.parse(field.sourceKey,text,1.0).getJSONArray("issues")
                                !FormOcrConfig.needsSpecialist((0 until issues.length()).map(issues::getString))
                            },useLatinPrior=route=="latin",useNumericBeam=route in setOf("numeric","date"),
                                horizontalScale=if(route in setOf("numeric","date") && reader.directory==FormOcrConfig.FAST_NUMERIC_DIRECTORY)FormOcrConfig.LATIN_NUMERIC_HORIZONTAL_SCALE else 1.0,
                                fieldGrammar=CtcFieldGrammar(configuration.grammar,field.sourceKey),
                                diagnosticOutput=if(route!="date")null else diagnosticDirectory?.let { root->{ values,steps,dictionary,raw->
                                    val directory=java.io.File(root,"posteriors").apply { mkdirs() }
                                    val file=java.io.File.createTempFile(field.fieldId.replace(Regex("[^A-Za-z0-9_-]"),"_")+"_",".f32.gz",directory)
                                    java.io.DataOutputStream(java.util.zip.GZIPOutputStream(file.outputStream())).use { output->values.forEach(output::writeFloat) }
                                    java.io.File(file.path+".json").writeText(JSONObject().put("field",field.fieldId).put("form",configuration.formType)
                                        .put("model",reader.directory).put("time_steps",steps).put("dictionary",org.json.JSONArray(dictionary))
                                        .put("raw",raw.text).put("confidence",raw.confidence).toString())
                                } },rawReading={ greedy,decoded,score ->
                                    rawData.ocr(field.fieldId,route,reader.directory,greedy,decoded,score,pixels.width,pixels.height)
                                })
                            readTextLines(crop,route,field.fieldId in singleLineFields) { pixels->
                                val original=readFast(pixels)
                                if(route=="numeric" && reader.directory==FormOcrConfig.FAST_NUMERIC_DIRECTORY && field.sourceKey.endsWith("bp_mmhg") &&
                                    PRESSURE_PAIR.matchEntire(MobileGrammar.normalize(original.text))==null) {
                                    val values=IntArray(pixels.width*pixels.height);pixels.getPixels(values,0,pixels.width,0,0,pixels.width,pixels.height)
                                    val bytes=java.nio.ByteBuffer.allocate(values.size*4);values.forEach(bytes::putInt)
                                    val key=java.security.MessageDigest.getInstance("SHA-256").digest(bytes.array()).joinToString("") { "%02x".format(it) }
                                    if(!pressurePairCache.containsKey(key)) {
                                        val left=PressurePairCrop.component(pixels,"systolic_bp_mmhg")
                                        val right=PressurePairCrop.component(pixels,"diastolic_bp_mmhg")
                                        try {
                                            pressurePairCache[key]=if(left!=null && right!=null) {
                                                diagnosticCrop(left,"ocr",field.fieldId+"_pressure_0");diagnosticCrop(right,"ocr",field.fieldId+"_pressure_1")
                                                val parts=listOf(readFast(left),readFast(right))
                                                if(parts.all { Regex("\\d{1,6}").matches(it.text) })
                                                    PpOcrResult(parts.joinToString("/") { it.text },minOf(.65f,parts.minOf { it.confidence })) else null
                                            } else null
                                        } finally { left?.recycle();right?.recycle() }
                                    }
                                    pressurePairCache[key]?.copy(unconstrainedText=original.text) ?: original
                                } else original
                            }
                        }
                    }
                    val numericIssues = if (route in setOf("numeric", "date"))
                        configuration.grammar.parse(field.sourceKey, candidate.text, candidate.confidence.toDouble()).getJSONArray("issues") else null
                    if (FormOcrConfig.INVALID_NUMERIC_SPECIALIST_FALLBACK && reader.engine == FormOcrConfig.Engine.PP_OCR &&
                        numericIssues != null && (FormOcrConfig.needsSpecialist((0 until numericIssues.length()).map(numericIssues::getString)) ||
                            (route=="date" && FormOcrConfig.needsDateConfirmation(candidate)))) {
                        specialistRetries[field.fieldId] = route to directory
                        candidate.copy(confidence = minOf(.3f, candidate.confidence))
                    } else if (route == "arabic" && reader.engine == FormOcrConfig.Engine.PP_OCR &&
                        !ArabicCtcDecoding.containsArabicLetters(candidate.text)) {
                        candidate.copy(confidence = 0f)
                    } else candidate
                } finally { crop.recycle() }
                diagnosticDirectory?.let { root->
                    java.io.File(root,"readings.jsonl").appendText(JSONObject().put("field",field.fieldId).put("route",route)
                        .put("text",result.text).put("confidence",result.confidence).put("unconstrained_text",result.unconstrainedText).toString()+"\n")
                }
                if (result.confidence <= .3f && route in setOf("latin","arabic")) {
                    routes[field.fieldId] = listOf("latin","arabic")
                }
                val previous = results[field.fieldId]
                val scored = result.copy(confidence = OcrReaderRouting.score(result.text, result.confidence, route))
                if(route in setOf("latin","arabic")) scriptScores.getOrPut(field.fieldId) { mutableListOf() }.add(scored.confidence)
                if (previous == null || scored.confidence > previous.confidence) {
                    results[field.fieldId] = scored
                }
            }
        }
        // Retry invalid numbers/dates together, loading each specialist once.
        // Keep the initial CTC result until the actual specialist read completes.
        val retryStarted=android.os.SystemClock.elapsedRealtime()
        var retryCount=0
        for (route in listOf("numeric", "date")) {
            val retryFields = fields.filter { specialistRetries[it.fieldId]?.first == route }
            if (retryFields.isEmpty()) continue
            if (fastRecognizerDelegate.isInitialized()) fastRecognizer.close()
            activeFastDirectory = null
            for (field in retryFields) {
                if(retryCount>=FormOcrConfig.MAX_SPECIALIST_RETRIES || android.os.SystemClock.elapsedRealtime()-retryStarted>=FormOcrConfig.SPECIALIST_RETRY_BUDGET_MS)break
                retryCount++
                val crop = rectifyDetection(source, matches.getValue(field.fieldId), configuration.handwritingCropPadding)
                results[field.fieldId] = try {
                    val fallback=handwritingRecognizer.recognize(crop, specialistRetries.getValue(field.fieldId).second,
                        retryStarted+FormOcrConfig.SPECIALIST_RETRY_BUDGET_MS,
                        rawReading={ text,score->rawData.ocr(field.fieldId,route,specialistRetries.getValue(field.fieldId).second,text,text,score,crop.width,crop.height) })
                    val previous=results.getValue(field.fieldId)
                    val old=FormFieldValidation.check(configuration.formType,field.fieldId,previous.text,previous.confidence)
                    val next=FormFieldValidation.check(configuration.formType,field.fieldId,fallback.text,fallback.confidence)
                    val supportedFallback=fallback.copy(unconstrainedText=previous.unconstrainedText ?: previous.text)
                    when {
                        !fallback.completed || fallback.text.isBlank() -> previous
                        route=="date" && !CtcFieldGrammar(configuration.grammar,field.sourceKey).preservesDateParts(previous.text,fallback.text) -> previous
                        old.malformed && !next.malformed -> supportedFallback
                        !old.malformed && next.malformed -> previous
                        next.confidence > old.confidence -> supportedFallback
                        else -> previous
                    }
                } finally { crop.recycle() }
            }
        }
        if(FormOcrConfig.LATIN_HANDWRITING_SECOND_PASS) {
            // Script selection and all number/date reads have already completed.
            // A winning Arabic reading is preserved; only uncertain Latin text is eligible.
            val eligible=fields.filter { "latin" in routes.getValue(it.fieldId) && results[it.fieldId]?.let(FormOcrConfig::attemptLatinHandwriting)==true }
            if(eligible.isNotEmpty()) {
                if(handwritingRecognizerDelegate.isInitialized())handwritingRecognizer.close()
                if(fastRecognizerDelegate.isInitialized())fastRecognizer.close()
                activeFastDirectory=FormOcrConfig.LATIN_HANDWRITING_DIRECTORY
                val started=android.os.SystemClock.elapsedRealtime();var reads=0
                for(field in eligible) {
                    if(reads>=FormOcrConfig.MAX_LATIN_HANDWRITING_CROPS || android.os.SystemClock.elapsedRealtime()-started>=FormOcrConfig.LATIN_HANDWRITING_BUDGET_MS)break
                    val crop=rectifyDetection(source,matches.getValue(field.fieldId),configuration.handwritingCropPadding)
                    val lines=OcrTextLines.split(crop,field.fieldId in singleLineFields)
                    try {
                        val parts=mutableListOf<PpOcrResult>()
                        for((index,line) in lines.withIndex()) {
                            if(reads>=FormOcrConfig.MAX_LATIN_HANDWRITING_CROPS || android.os.SystemClock.elapsedRealtime()-started>=FormOcrConfig.LATIN_HANDWRITING_BUDGET_MS)break
                            reads++
                            parts.add(fastRecognizer.recognize(line,FormOcrConfig.LATIN_HANDWRITING_DIRECTORY,useLatinPrior=true,
                                diagnosticView={ view->diagnosticCrop(view,"ocr",field.fieldId+"_latin_handwriting_"+index) },
                                fieldGrammar=CtcFieldGrammar(configuration.grammar,field.sourceKey),
                                rawReading={ greedy,decoded,score->rawData.ocr(field.fieldId,"latin",FormOcrConfig.LATIN_HANDWRITING_DIRECTORY,greedy,decoded,score,line.width,line.height) }))
                        }
                        if(parts.size==lines.size) {
                            val candidate=PpOcrResult(parts.joinToString(" ") { it.text }.trim(),parts.minOf { it.confidence })
                            val original=results.getValue(field.fieldId)
                            if(FormOcrConfig.useLatinHandwriting(original,candidate))results[field.fieldId]=candidate.copy(confidence=minOf(.65f,candidate.confidence),unconstrainedText=original.text)
                        }
                    }finally{lines.filter { it!==crop }.forEach(Bitmap::recycle);crop.recycle()}
                }
            }
        }
        return results.mapValues { (key,result) ->
            val scores=scriptScores[key].orEmpty().sortedDescending()
            if (scores.size>1 && scores[0]-scores[1]<.15f) result.copy(confidence = minOf(.5f,result.confidence)) else result
        }
    }

    private fun readTextLines(crop: Bitmap, route: String,singleLine:Boolean, read: (Bitmap)->PpOcrResult): PpOcrResult {
        if(route !in setOf("latin","arabic")) return read(crop)
        val lines=OcrTextLines.split(crop,singleLine)
        return try {
            val results=lines.map(read)
            PpOcrResult(results.joinToString(" ") { it.text }.trim(),results.minOf { it.confidence },
                results.joinToString(" ") { it.unconstrainedText ?: it.text }.trim())
        } finally { lines.filter { it!==crop }.forEach(Bitmap::recycle) }
    }

    private fun JSONObject.toDetectorConfiguration() = DetectorConfiguration(
        modelPath = getString("model"),
        inputSize = getJSONObject("input").getInt("width"),
        confidenceThreshold = getDouble("confidence_threshold").toFloat(),
        iouThreshold = optDouble("iou_threshold", 0.45).toFloat(),
        maximumDetections = optInt("maximum_detections", 150),
        fieldRefinement = optBoolean("field_refinement", false),
        localConfidenceThreshold = optDouble("local_confidence_threshold", 0.5).toFloat(),
        localPresenceConfidenceThreshold = optDouble("local_presence_confidence_threshold", 0.5).toFloat(),
    )

    private fun JSONObject.toCheckboxLinearModel(): CheckboxLinearModel {
        val values = optJSONArray("weights")
        return CheckboxLinearModel(
            inputSize = getInt("input_size"),
            threshold = getDouble("threshold").toFloat(),
            intercept = optDouble("intercept",0.0).toFloat(),
            weights = FloatArray(values?.length() ?: 0) { values!!.getDouble(it).toFloat() },
            modelPath = optString("model").takeIf { it.isNotEmpty() },
        )
    }

    private fun checkboxProbability(model: CheckboxLinearModel, bitmap: Bitmap): Float {
        val path=model.modelPath ?: return model.probability(bitmap)
        val session=sessions.getOrPut(path) { sessionLoader.load(path) }
        val scaled=Bitmap.createScaledBitmap(bitmap,model.inputSize,model.inputSize,true)
        val count=model.inputSize*model.inputSize;val pixels=IntArray(count)
        scaled.getPixels(pixels,0,model.inputSize,0,0,model.inputSize,model.inputSize)
        if(scaled!==bitmap) scaled.recycle()
        val data=FloatArray(count*3)
        pixels.forEachIndexed { i,p ->
            data[i]=Color.blue(p)/127.5f-1f;data[count+i]=Color.green(p)/127.5f-1f;data[count*2+i]=Color.red(p)/127.5f-1f
        }
        OnnxTensor.createTensor(environment,FloatBuffer.wrap(data),longArrayOf(1,3,model.inputSize.toLong(),model.inputSize.toLong())).use { tensor ->
            session.run(mapOf(session.inputNames.first() to tensor)).use { result ->
                val logit=(result[0] as OnnxTensor).floatBuffer.get(0)
                return CheckboxMarkEvidence.refine(bitmap,(1.0/(1.0+kotlin.math.exp(-logit.toDouble()))).toFloat())
            }
        }
    }

    private fun runObbModel(bitmap: Bitmap, detector: DetectorConfiguration, expectedClassCount: Int): List<OrientedBox> {
        val prepared = letterbox(bitmap, detector.inputSize)
        val data = FloatArray(3 * detector.inputSize * detector.inputSize)
        var redOffset = 0
        var greenOffset = detector.inputSize * detector.inputSize
        var blueOffset = greenOffset * 2
        val pixels = IntArray(detector.inputSize * detector.inputSize)
        prepared.bitmap.getPixels(pixels, 0, detector.inputSize, 0, 0, detector.inputSize, detector.inputSize)
        if (prepared.bitmap !== bitmap) prepared.bitmap.recycle()
        pixels.forEach { pixel ->
            data[redOffset++] = Color.red(pixel) / 255f
            data[greenOffset++] = Color.green(pixel) / 255f
            data[blueOffset++] = Color.blue(pixel) / 255f
        }

        val session = sessions.getOrPut(detector.modelPath) {
            sessionLoader.load(detector.modelPath)
        }
        val inputName = session.inputNames.first()
        OnnxTensor.createTensor(
            environment,
            FloatBuffer.wrap(data),
            longArrayOf(1, 3, detector.inputSize.toLong(), detector.inputSize.toLong()),
        ).use { input ->
            session.run(mapOf(inputName to input)).use { result ->
                val tensor = result[0] as OnnxTensor
                val shape = tensor.info.shape
                require(shape.size == 3) { "Unexpected YOLO output shape" }
                val channels = shape[1].toInt()
                val candidates = shape[2].toInt()
                val classCount = channels - 5
                require(classCount == expectedClassCount) { "YOLO class count does not match its configuration" }
                val values = tensor.floatBuffer.let { buffer: FloatBuffer ->
                    FloatArray(buffer.remaining()).also(buffer::get)
                }
                val detections = mutableListOf<OrientedBox>()
                for (candidate in 0 until candidates) {
                    var classId = 0
                    var confidence = values[4 * candidates + candidate]
                    for (index in 1 until classCount) {
                        val score = values[(4 + index) * candidates + candidate]
                        if (score > confidence) {
                            confidence = score
                            classId = index
                        }
                    }
                    if (confidence < detector.confidenceThreshold) continue
                    val angle = values[(channels - 1) * candidates + candidate]
                    val detection = OrientedBox(
                        centerX = (values[candidate] - prepared.left) / prepared.scale,
                        centerY = (values[candidates + candidate] - prepared.top) / prepared.scale,
                        width = values[2 * candidates + candidate] / prepared.scale,
                        height = values[3 * candidates + candidate] / prepared.scale,
                        angle = angle,
                        confidence = confidence,
                        classId = classId,
                    )
                    if (detection.width >= 2f && detection.height >= 2f) detections += detection
                }
                return nonMaximumSuppression(detections, detector.iouThreshold, detector.maximumDetections)
            }
        }
    }

    private fun refineMissingHandwriting(
        source: Bitmap,
        detector: DetectorConfiguration,
        fields: List<AnchoredFieldRegion>,
        handwriting: List<OrientedBox>,
    ): List<OrientedBox> {
        val initial = HandwritingFieldMatcher.match(fields, handwriting)
        val refined = handwriting.toMutableList()
        fields.filterNot { it.fieldId in initial }.forEach { field ->
            val region = field.region
            val margin = (region[2] - region[0]) * 0.05f
            val expanded = floatArrayOf(region[0] - margin, region[1] - 1f, region[2] + margin, region[3] + 1f)
            val corners = localCorners(field.anchor, expanded)
            val crop = rectify(source, field.anchor, expanded)
            if (!hasVisibleVariation(crop)) {
                crop.recycle()
                return@forEach
            }
            val mapped = try {
                val localToPage = Matrix().apply {
                    setPolyToPoly(floatArrayOf(0f, 0f, crop.width.toFloat(), 0f, crop.width.toFloat(), crop.height.toFloat(), 0f, crop.height.toFloat()), 0, corners, 0, 4)
                }
                val localThreshold = if (field.requireCenterInside)
                    max(detector.localConfidenceThreshold, detector.localPresenceConfidenceThreshold)
                    else detector.localConfidenceThreshold
                val localDetector = detector.copy(confidenceThreshold = max(detector.confidenceThreshold, localThreshold))
                runObbModel(crop, localDetector, 1).map { box ->
                    val points = localCorners(box, floatArrayOf(0f, 0f, 1f, 1f))
                    localToPage.mapPoints(points)
                    var width = (distance(points, 0, 1) + distance(points, 2, 3)) * 0.5f
                    var height = (distance(points, 1, 2) + distance(points, 3, 0)) * 0.5f
                    var angle = kotlin.math.atan2(points[3] - points[1], points[2] - points[0])
                    if (height > width) {
                        val previousWidth = width
                        width = height; height = previousWidth
                        angle += (Math.PI / 2).toFloat()
                    }
                    while (angle > Math.PI / 2) angle -= Math.PI.toFloat()
                    while (angle < -Math.PI / 2) angle += Math.PI.toFloat()
                    box.copy(
                        centerX = (points[0] + points[2] + points[4] + points[6]) / 4f,
                        centerY = (points[1] + points[3] + points[5] + points[7]) / 4f,
                        width = width, height = height, angle = angle,
                    )
                }
            } finally {
                crop.recycle()
            }
            mapped.filter { HandwritingFieldMatcher.match(listOf(field.copy(requireCenterInside = true)), listOf(it)).isNotEmpty() }
                .sortedByDescending(OrientedBox::confidence)
                .forEach { candidate ->
                    if (refined.none { axisAlignedIou(candidate, it) > 0.5f }) refined += candidate
                }
        }
        return refined
    }

    private fun hasVisibleVariation(bitmap: Bitmap): Boolean {
        val pixels = IntArray(bitmap.width * bitmap.height)
        bitmap.getPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
        val minimum = intArrayOf(255, 255, 255)
        val maximum = intArrayOf(0, 0, 0)
        for (pixel in pixels) {
            for (channel in 0..2) {
                val value = (pixel ushr ((2 - channel) * 8)) and 255
                minimum[channel] = minOf(minimum[channel], value)
                maximum[channel] = maxOf(maximum[channel], value)
                if (maximum[channel] - minimum[channel] > 1) return true
            }
        }
        return false
    }

    private fun canonicalAnchorGeometry(detections: Map<Int, OrientedBox>, specifications: List<Anchor>, observed: Map<Int, OrientedBox>, offsetX: Float = 0f, offsetY: Float = 0f): Map<Int, OrientedBox> =
        detections.mapValues { (classId, detection) ->
            val canonical = specifications.firstOrNull { it.classId == classId }?.canonicalAnchor
                ?: return@mapValues detection
            val reference = detection.copy(
                centerX = (canonical[0] + canonical[2]) * 0.5f * CANONICAL_WIDTH + offsetX,
                centerY = (canonical[1] + canonical[3]) * 0.5f * CANONICAL_HEIGHT + offsetY,
                width = (canonical[2] - canonical[0]) * CANONICAL_WIDTH,
                height = (canonical[3] - canonical[1]) * CANONICAL_HEIGHT, angle = 0f)
            val references = specifications.mapNotNull { spec ->
                val c = spec.canonicalAnchor ?: return@mapNotNull null
                spec.classId to OrientedBox((c[0]+c[2])*.5f*CANONICAL_WIDTH+offsetX,
                    (c[1]+c[3])*.5f*CANONICAL_HEIGHT+offsetY, (c[2]-c[0])*CANONICAL_WIDTH,
                    (c[3]-c[1])*CANONICAL_HEIGHT, 0f, 1f, spec.classId)
            }.toMap()
            LocalFormGeometry.locate(reference, references, observed)
        }

    private fun rectify(source: Bitmap, anchor: OrientedBox, relative: FloatArray): Bitmap {
        val corners = localCorners(anchor, relative)
        val width = max(32, distance(corners, 0, 1).toInt())
        val height = max(24, distance(corners, 1, 2).toInt())
        val destination = floatArrayOf(0f, 0f, width.toFloat(), 0f, width.toFloat(), height.toFloat(), 0f, height.toFloat())
        val matrix = Matrix().apply { setPolyToPoly(corners, 0, destination, 0, 4) }
        return Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also { output ->
            Canvas(output).apply {
                drawColor(Color.WHITE)
                drawBitmap(source, matrix, Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG))
            }
        }
    }

    private fun rectifyDetection(source: Bitmap, detection: OrientedBox, padding: Float): Bitmap {
        val horizontalPadding = max(4f, detection.height * padding)
        val verticalPadding = max(3f, detection.height * padding)
        val padded = detection.copy(
            width = detection.width + horizontalPadding * 2f,
            height = detection.height + verticalPadding * 2f,
        )
        return rectify(source, padded, floatArrayOf(0f, 0f, 1f, 1f))
    }

    /**
     * Printed labels can be locally accurate while the camera introduces enough perspective skew
     * to move the tiny checkbox crops. Four labels spanning the page register those choice regions
     * back to the canonical form geometry. Text assignment remains on the original image.
     */
    private fun registerFormForCheckboxes(
        source: Bitmap,
        detections: Map<Int, OrientedBox>,
        anchors: List<Anchor>,
    ): RegisteredForm? {
        val byClass = anchors.associateBy(Anchor::classId)
        if (REGISTRATION_ANCHORS.any { it !in detections || byClass[it]?.canonicalAnchor == null }) return null
        val sourcePoints = REGISTRATION_ANCHORS.flatMap { classId ->
            detections.getValue(classId).let { listOf(it.centerX, it.centerY) }
        }.toFloatArray()
        val destinationPoints = REGISTRATION_ANCHORS.flatMap { classId ->
            val canonical = byClass.getValue(classId).canonicalAnchor!!
            listOf(
                (canonical[0] + canonical[2]) * 0.5f * source.width,
                (canonical[1] + canonical[3]) * 0.5f * source.height,
            )
        }.toFloatArray()
        val matrix = Matrix()
        if (!matrix.setPolyToPoly(sourcePoints, 0, destinationPoints, 0, 4)) return null
        val corrected = Bitmap.createBitmap(source.width, source.height, Bitmap.Config.ARGB_8888).also { output ->
            Canvas(output).apply {
                drawColor(Color.WHITE)
                drawBitmap(source, matrix, Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG))
            }
        }
        val canonicalDetections = anchors.mapNotNull { anchor ->
            val detected = detections[anchor.classId] ?: return@mapNotNull null
            val canonical = anchor.canonicalAnchor ?: return@mapNotNull null
            anchor.classId to OrientedBox(
                centerX = (canonical[0] + canonical[2]) * 0.5f * source.width,
                centerY = (canonical[1] + canonical[3]) * 0.5f * source.height,
                width = (canonical[2] - canonical[0]) * source.width,
                height = (canonical[3] - canonical[1]) * source.height,
                angle = 0f,
                confidence = detected.confidence,
                classId = anchor.classId,
            )
        }.toMap()
        return RegisteredForm(corrected, canonicalDetections)
    }

    private fun selectSingleChoice(
        inkScores: Map<ChoiceOption, Float>,
        blueScores: Map<ChoiceOption, Float>,
        fullScores: Map<ChoiceOption, Float>,
    ): List<ChoiceOption> {
        if (inkScores.isEmpty()) return emptyList()
        fun winner(scores: Map<ChoiceOption, Float>, minimum: Float, gap: Float): ChoiceOption? {
            val ordered = scores.entries.sortedByDescending { it.value }
            val first = ordered.first()
            val second = ordered.getOrNull(1)?.value ?: 0f
            return first.key.takeIf { first.value >= minimum && first.value - second >= gap }
        }
        val selected = blueScores.maxByOrNull { it.value }?.takeIf { it.value >= BLUE_INK_THRESHOLD }?.key
            ?: winner(inkScores, SINGLE_CENTER_MINIMUM, SINGLE_CENTER_GAP)
            ?: winner(fullScores, SINGLE_FULL_MINIMUM, SINGLE_FULL_GAP)
        return listOfNotNull(selected)
    }

    private fun selectMultipleChoices(
        options: List<ChoiceOption>,
        inkScores: Map<ChoiceOption, Float>,
        blueScores: Map<ChoiceOption, Float>,
    ): List<ChoiceOption> {
        val blue = options.filter { blueScores.getValue(it) >= BLUE_INK_THRESHOLD }
        if (blue.isNotEmpty()) return blue
        return options.chunked(4).flatMap { group ->
            val sorted = group.map(inkScores::getValue).sorted()
            val median = if (sorted.size % 2 == 0) {
                (sorted[sorted.size / 2 - 1] + sorted[sorted.size / 2]) * 0.5f
            } else sorted[sorted.size / 2]
            val maximum = sorted.lastOrNull() ?: 0f
            val selected = group.filter { option ->
                val score = inkScores.getValue(option)
                score >= MULTIPLE_CENTER_MINIMUM &&
                    score - median >= MULTIPLE_CENTER_GAP &&
                    score >= maximum * MULTIPLE_RELATIVE_MINIMUM
            }
            if (selected.isNotEmpty()) selected else group.filter { inkScores.getValue(it) >= MULTIPLE_NONZERO_MINIMUM }
                .takeIf { it.size == 1 }
                .orEmpty()
        }
    }

    // Form fields are free text. Never substitute the synthetic dataset's
    // example regions, provinces or clinic names for a recognizer's reading.
    private fun normalizeRecognizedText(value: String): String =
        Normalizer.normalize(value, Normalizer.Form.NFC).trim().replace(Regex("\\s+"), " ")

    private fun localCorners(anchor: OrientedBox, crop: FloatArray): FloatArray {
        val ux = cos(anchor.angle)
        val uy = sin(anchor.angle)
        val vx = -uy
        val vy = ux
        fun point(x: Float, y: Float): Pair<Float, Float> =
            (anchor.centerX + (x - 0.5f) * anchor.width * ux + (y - 0.5f) * anchor.height * vx) to
                (anchor.centerY + (x - 0.5f) * anchor.width * uy + (y - 0.5f) * anchor.height * vy)
        val points = listOf(point(crop[0], crop[1]), point(crop[2], crop[1]), point(crop[2], crop[3]), point(crop[0], crop[3]))
        return points.flatMap { listOf(it.first, it.second) }.toFloatArray()
    }

    private fun nonMaximumSuppression(
        candidates: List<OrientedBox>,
        threshold: Float,
        maximumDetections: Int,
    ): List<OrientedBox> {
        val sorted = candidates.sortedByDescending(OrientedBox::confidence)
        val kept = mutableListOf<OrientedBox>()
        for (candidate in sorted) {
            if (kept.size >= maximumDetections) break
            if (kept.none { it.classId == candidate.classId && axisAlignedIou(it, candidate) > threshold }) kept += candidate
        }
        return kept
    }

    /** Conservative NMS approximation; final crops still preserve the OBB angle. */
    private fun axisAlignedIou(first: OrientedBox, second: OrientedBox): Float {
        val firstBounds = first.axisAlignedBounds()
        val secondBounds = second.axisAlignedBounds()
        val (firstLeft, firstTop, firstRight, firstBottom) = firstBounds
        val (secondLeft, secondTop, secondRight, secondBottom) = secondBounds
        val intersection = max(0f, min(firstRight, secondRight) - max(firstLeft, secondLeft)) *
            max(0f, min(firstBottom, secondBottom) - max(firstTop, secondTop))
        val union = (firstRight - firstLeft) * (firstBottom - firstTop) +
            (secondRight - secondLeft) * (secondBottom - secondTop) - intersection
        return if (union <= 0f) 0f else intersection / union
    }

    private fun inkRatio(bitmap: Bitmap, trimBorder: Boolean): Float {
        val pixels = IntArray(bitmap.width * bitmap.height)
        bitmap.getPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
        // Keep only the center third so a slightly shifted printed box border cannot look checked.
        val marginX = if (trimBorder) max(1, bitmap.width / 3) else 0
        val marginY = if (trimBorder) max(1, bitmap.height / 3) else 0
        val gray = buildList {
            for (y in marginY until bitmap.height - marginY) for (x in marginX until bitmap.width - marginX) {
                val pixel = pixels[y * bitmap.width + x]
                add(Color.red(pixel) * 0.299f + Color.green(pixel) * 0.587f + Color.blue(pixel) * 0.114f)
            }
        }
        val threshold = min(190f, gray.average().toFloat() * 0.78f)
        return gray.count { it < threshold }.toFloat() / max(1, gray.size)
    }

    private fun blueInkRatio(bitmap: Bitmap): Float {
        val pixels = IntArray(bitmap.width * bitmap.height)
        bitmap.getPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
        return pixels.count { Color.blue(it) - Color.red(it) > 10 }.toFloat() / max(1, pixels.size)
    }

    private fun horizontalInkSpread(bitmap: Bitmap): Float {
        val pixels = IntArray(bitmap.width * bitmap.height)
        bitmap.getPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
        val marginX = max(1, bitmap.width / 3)
        val marginY = max(1, bitmap.height / 3)
        val samples = mutableListOf<Pair<Int, Float>>()
        for (y in marginY until bitmap.height - marginY) for (x in marginX until bitmap.width - marginX) {
            val pixel = pixels[y * bitmap.width + x]
            samples += x to (Color.red(pixel) * 0.299f + Color.green(pixel) * 0.587f + Color.blue(pixel) * 0.114f)
        }
        if (samples.isEmpty()) return 0f
        val threshold = min(190f, samples.map { it.second }.average().toFloat() * 0.78f)
        val darkX = samples.filter { it.second < threshold }.map { it.first.toFloat() }
        if (darkX.isEmpty()) return 0f
        val mean = darkX.average().toFloat()
        return kotlin.math.sqrt(darkX.sumOf { (it - mean).toDouble() * (it - mean) }.toFloat() / darkX.size)
    }

    private fun checkboxConfidence(ratio: Float, threshold: Float): Float =
        (0.5f + min(0.49f, kotlin.math.abs(ratio - threshold) / max(threshold, 0.01f))).coerceIn(0f, 0.99f)

    private fun letterbox(source: Bitmap, size: Int): PreparedBitmap {
        val scale = min(size.toFloat() / source.width, size.toFloat() / source.height)
        val width = source.width * scale
        val height = source.height * scale
        val left = (size - width) / 2f
        val top = (size - height) / 2f
        val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        Canvas(bitmap).apply {
            drawColor(Color.rgb(114, 114, 114))
            drawBitmap(source, null, android.graphics.RectF(left, top, left + width, top + height), Paint(Paint.FILTER_BITMAP_FLAG))
        }
        return PreparedBitmap(bitmap, scale, left, top)
    }

    private fun openBitmap(value: String): Bitmap {
        val uri = Uri.parse(value)
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        require(bounds.outWidth > 0 && bounds.outHeight > 0) { "Unable to inspect captured form image" }
        var sampleSize = 1
        while (max(bounds.outWidth, bounds.outHeight) / sampleSize > MAX_DECODE_SIDE) sampleSize *= 2
        val options = BitmapFactory.Options().apply {
            inSampleSize = sampleSize
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val bitmap = context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) }
            ?: error("Unable to open captured form image")
        val orientation = context.contentResolver.openInputStream(uri)?.use { input ->
            ExifInterface(input).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        } ?: ExifInterface.ORIENTATION_NORMAL
        val rotation = when (orientation) {
            ExifInterface.ORIENTATION_ROTATE_90, ExifInterface.ORIENTATION_TRANSPOSE -> 90f
            ExifInterface.ORIENTATION_ROTATE_180, ExifInterface.ORIENTATION_FLIP_VERTICAL -> 180f
            ExifInterface.ORIENTATION_ROTATE_270, ExifInterface.ORIENTATION_TRANSVERSE -> 270f
            else -> 0f
        }
        val flipHorizontal = orientation in setOf(
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL,
            ExifInterface.ORIENTATION_TRANSPOSE,
            ExifInterface.ORIENTATION_TRANSVERSE,
        )
        if (rotation == 0f && !flipHorizontal) return bitmap
        val matrix = Matrix().apply {
            if (flipHorizontal) postScale(-1f, 1f)
            if (rotation != 0f) postRotate(rotation)
        }
        return Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
    }

    override fun close() {
        sessions.values.forEach(OrtSession::close)
        sessions.clear()
        if (handwritingRecognizerDelegate.isInitialized()) handwritingRecognizer.close()
        if (fastRecognizerDelegate.isInitialized()) fastRecognizer.close()
        activeFastDirectory = null
    }

    private fun OtaAssets.readJson(path: String) =
        open(path).bufferedReader().use { JSONObject(it.readText()) }

    private fun distance(points: FloatArray, firstPoint: Int, secondPoint: Int): Float {
        val dx = points[firstPoint * 2] - points[secondPoint * 2]
        val dy = points[firstPoint * 2 + 1] - points[secondPoint * 2 + 1]
        return kotlin.math.sqrt(dx * dx + dy * dy)
    }

    private data class ExpectedField(val key: String, val fixedValue: String?)
    private data class Configuration(
        val formType: String,
        val fields: List<ExpectedField>,
        val anchorDetector: DetectorConfiguration,
        val structureDetector: DetectorConfiguration?,
        val structureLayoutPath: String?,
        val handwritingDetector: DetectorConfiguration,
        val handwritingCropPadding: Float,
        val minimumInkRatio: Float,
        val checkboxClassifier: CheckboxLinearModel,
        val textModelDirectory: String,
        val numericModelDirectory: String,
        val dateModelDirectory: String,
        val arabicModelDirectory: String,
        val grammar: MobileGrammar,
        val registrationTemplatePath: String,
        val anchors: List<Anchor>,
    )
    private data class Anchor(
        val classId: Int,
        val fieldId: String,
        val type: String,
        val ocrRoute: String,
        val fixedValue: String,
        val sourceKey: String,
        val registeredChoice: Boolean,
        val crop: FloatArray,
        val canonicalAnchor: FloatArray?,
        val options: List<ChoiceOption>,
    )
    private data class RegisteredForm(val bitmap: Bitmap, val anchors: Map<Int, OrientedBox>)
    private data class DetectorConfiguration(
        val modelPath: String,
        val inputSize: Int,
        val confidenceThreshold: Float,
        val iouThreshold: Float,
        val maximumDetections: Int,
        val fieldRefinement: Boolean,
        val localConfidenceThreshold: Float,
        val localPresenceConfidenceThreshold: Float,
    )
    private data class ChoiceOption(
        val id: String,
        val crop: FloatArray,
        val threshold: Float?,
        val trimBorder: Boolean,
        val handwritingPresence: Boolean,
    )
    private data class PreparedBitmap(val bitmap: Bitmap, val scale: Float, val left: Float, val top: Float)

    private data class CheckboxLinearModel(
        val inputSize: Int,
        val threshold: Float,
        val intercept: Float,
        val weights: FloatArray,
        val modelPath: String? = null,
    ) {
        fun probability(bitmap: Bitmap): Float {
            val scaled = Bitmap.createScaledBitmap(bitmap, inputSize, inputSize, true)
            val pixels = IntArray(inputSize * inputSize)
            scaled.getPixels(pixels, 0, inputSize, 0, 0, inputSize, inputSize)
            val gray = FloatArray(pixels.size) { index ->
                val pixel = pixels[index]
                Color.red(pixel) * 0.299f + Color.green(pixel) * 0.587f + Color.blue(pixel) * 0.114f
            }
            val mean = gray.average().toFloat()
            val standardDeviation = kotlin.math.sqrt(
                gray.sumOf { value -> ((value - mean) * (value - mean)).toDouble() }.toFloat() / max(1, gray.size),
            ).coerceAtLeast(8f)
            var logit = intercept
            gray.forEachIndexed { index, value -> logit += weights[index] * ((value - mean) / standardDeviation) }
            val chroma = FloatArray(pixels.size) { index ->
                val pixel = pixels[index]
                (Color.blue(pixel) - Color.red(pixel)).toFloat()
            }
            val chromaMean = chroma.average().toFloat()
            val chromaStd = kotlin.math.sqrt(
                chroma.sumOf { value -> ((value - chromaMean) * (value - chromaMean)).toDouble() }.toFloat() /
                    max(1, chroma.size),
            )
            logit += weights[gray.size] * (chromaMean / 64f)
            logit += weights[gray.size + 1] * (chromaStd / 64f)
            return (1f / (1f + kotlin.math.exp(-logit.coerceIn(-30f, 30f))))
        }
    }

    private companion object {
        val UNIT_CROP=floatArrayOf(0f,0f,1f,1f)
        val PRESSURE_PAIR = Regex("^(\\d{1,3}(?:[.,]\\d+)?)\\s*/\\s*(\\d{1,3}(?:[.,]\\d+)?)\\s*(mm\\s*hg|cm\\s*hg|kpa)?$", RegexOption.IGNORE_CASE)
        val SAFE_ID = Regex("[A-Za-z][A-Za-z0-9_]*")
        val NUMERIC_PATTERN = Regex("[+-]?\\d+(?:[.,/:-]\\d+)*(?:%)?")
        val TEXT_FIELD_TYPES = setOf("text", "number", "numeric")
        val REGISTRATION_ANCHORS = listOf(0, 2, 7, 9)
        val REGISTERED_CHOICE_FIELDS = setOf("health_facility_type", "risk_factors")
        const val BLUE_INK_THRESHOLD = 0.001f
        const val BOOLEAN_INK_THRESHOLD = 0.01f
        const val BOOLEAN_HORIZONTAL_SPREAD = 0.7f
        const val BOOLEAN_SPARSE_MARK_MAXIMUM = 0.06f
        const val SINGLE_CENTER_MINIMUM = 0.01f
        const val SINGLE_CENTER_GAP = 0.01f
        const val SINGLE_FULL_MINIMUM = 0.02f
        const val SINGLE_FULL_GAP = 0.02f
        const val MULTIPLE_CENTER_MINIMUM = 0.03f
        const val MULTIPLE_CENTER_GAP = 0.03f
        const val MULTIPLE_RELATIVE_MINIMUM = 0.35f
        const val MULTIPLE_NONZERO_MINIMUM = 0.005f
        const val CANONICAL_WIDTH = 1654f
        const val CANONICAL_HEIGHT = 2339f
        const val MAX_DECODE_SIDE = 4096
    }
}
