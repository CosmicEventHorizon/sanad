package com.sanad.app.infrastructure.persistence

import android.content.Context
import com.sanad.app.domain.model.*
import com.sanad.app.domain.repository.IPatientSessionStore
import org.json.JSONObject
import org.json.JSONArray

/** App-private workflow state; never included in public OTA configuration. */
class AndroidPatientSessionStore(context: Context, preferenceName: String = "active_patient_session"): IPatientSessionStore {
    private val prefs=context.getSharedPreferences(preferenceName,Context.MODE_PRIVATE)
    override fun load(): PatientSession? = prefs.getString("session",null)?.let { raw ->
        val json=JSONObject(raw);val patient=json.getJSONObject("patient");val forms=json.optJSONArray("forms") ?: JSONArray()
        PatientSession(json.getString("id"),SessionPatient(patient.getString("cin"),patient.optString("first_name"),patient.optString("last_name"),patient.optString("date_of_birth"),patient.optString("id").takeIf { it.isNotBlank() && it!="null" }),
            (0 until forms.length()).map { val f=forms.getJSONObject(it);SessionForm(f.getString("record_id"),f.getString("form_type")) })
    }
    override fun save(session: PatientSession?) {
        val editor=prefs.edit()
        if(session==null)editor.remove("session")
        else {
            val p=session.patient
            val json=JSONObject().put("id",session.id).put("patient",JSONObject().put("id",p.patientId ?: JSONObject.NULL).put("cin",p.cin).put("first_name",p.firstName).put("last_name",p.lastName).put("date_of_birth",p.dateOfBirth))
                .put("forms",JSONArray(session.forms.map { JSONObject().put("record_id",it.recordId).put("form_type",it.formType) }))
            editor.putString("session",json.toString())
        }
        editor.apply()
    }
}
