package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.model.RecognizedField
import org.json.JSONArray
import org.json.JSONObject

/** Immutable training snapshot, separate from parsed values and subsequent edits. */
class RawRecordData(private val formType:String,release:String?=null) {
    private val observations=JSONArray()
    private val observed=mutableSetOf<String>()
    private val root=JSONObject().put("schema_version",1).put("form_type",formType)
        .put("stage","before_field_processing").put("capture_source","model_outputs")
        .put("pipeline_release",release ?: JSONObject.NULL)
    fun ocr(field:String,route:String,reader:String,raw:String,decoded:String,confidence:Float,width:Int,height:Int) {
        observed+=field
        observations.put(JSONObject().put("field",field).put("kind","ocr").put("route",route).put("reader",reader)
            .put("raw_text",raw).put("decoded_text",decoded).put("model_confidence",number(confidence))
            .put("crop_width",width).put("crop_height",height))
    }
    fun checkbox(field:String,option:String?,probability:Float,observable:Boolean) {
        if(observable)observed+=field
        observations.put(JSONObject().put("field",field).put("kind","checkbox").put("option",option ?: JSONObject.NULL)
            .put("probability",number(probability)).put("observable",observable))
    }
    fun mark(field:String,text:String,confidence:Float) {
        observed+=field
        observations.put(JSONObject().put("field",field).put("kind","handwritten_mark").put("raw_text",text).put("confidence",number(confidence)))
    }
    fun geometry(width:Int,height:Int,details:JSONObject,boxes:JSONObject) {
        root.put("preprocessing",details).put("image_width",width).put("image_height",height)
            .put("field_boxes",boxes).put("coordinate_space","standardized_page_pixels")
    }
    fun finish(fields:List<RecognizedField>):String {
        val values=fieldValues(fields)
        fields.forEach { values.getJSONObject(it.key).put("observed",it.key in observed) }
        return root.put("fields",values).put("observations",observations).toString()
    }
    companion object {
        private fun number(value:Float):Any = if(value.isFinite())value else JSONObject.NULL
        private fun fieldValues(fields:List<RecognizedField>) = JSONObject().also { json ->
            fields.forEach { field -> json.put(field.key,JSONObject().put("raw_value",field.rawValue).put("field_confidence",number(field.confidence))) }
        }
        fun fromFields(formType:String,fields:List<RecognizedField>,fullText:String?=null):String =
            JSONObject().put("schema_version",1).put("form_type",formType).put("stage","before_field_processing")
                .put("capture_source","field_raw_values").put("fields",fieldValues(fields)).also { json ->
                    if(fullText!=null)json.put("raw_text",fullText)
                }.toString()
    }
}
