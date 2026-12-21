package com.sanad.app.infrastructure.persistence.database

import com.sanad.app.domain.schema.FormType
import com.sanad.app.domain.schema.SchemaFields
import org.json.JSONArray

/** Read-only compatibility boundary for v1/v2 data; never emitted by new records. */
object LegacyFields {
    private val names = mapOf(
        "pregnancy_monitoring" to FormType.RecordDetails,
        "identification_and_history" to FormType.MotherHistory,
        "current_pregnancy" to FormType.Pregnancy,
        "labor_and_delivery" to FormType.Delivery,
        "early_postpartum_mother" to FormType.MotherEarlyPP,
        "early_postnatal_newborn" to FormType.NeonateEarlyPN,
        "late_postpartum_mother" to FormType.MotherLatePP,
        "late_postnatal_newborn" to FormType.NeonateLatePN,
    )
    fun form(value: String): FormType? = runCatching { FormType.valueOf(value) }.getOrNull() ?: names[value]
    fun convert(form: FormType, old: Map<String,String>): Map<String,String> = buildMap {
        val allowed = SchemaFields.types.getValue(form.name)
        for ((source,value) in old) {
            var key = source.replace("visits[", "PregnancyVisit[")
                .replace("previous_pregnancy_anomalies[", "MotherHistoryPregnancyAnomaly[")
                .replace("previous_deliveries[", "MotherHistoryDelivery[")
                .replace("follow_up_contacted", "outreach_visits")
            if (key.startsWith("family_history.") || key.startsWith("woman_history.")) key = key.replace('.', '_')
            key = when(key) {
                "patient_full_name" -> if(form == FormType.RecordDetails) "parturient_name" else "patient_name"
                "other_risk_factors", "other_risk_factor" -> "risk_factors_other"
                else -> key
            }
            if (key in allowed) { put(key,value); continue }
            val selected = runCatching { JSONArray(value).let { a -> (0 until a.length()).map { a.getString(it).lowercase() }.toSet() } }
                .getOrElse { value.split(',').map { it.trim().lowercase() }.filter(String::isNotBlank).toSet() }
            val prefix = when(key) { "breast_condition" -> "breast_conditions"; "instrument" -> "instruments"; else -> key }
            if (selected.isNotEmpty()) for (field in allowed.keys) {
                if (field.startsWith(prefix + "_") && allowed[field] == "BOOLEAN") put(field, field.removePrefix(prefix + "_").let { it in selected }.toString())
            }
        }
        if (old["perineum_condition"] == "REPAIRED") { remove("perineum_condition"); put("perineum_repaired","true") }
        // TODO(legacy-evidence): narrative medications/advice do not prove a checked
        // Boolean. Invalid values are archived and left null during conversion.
    }
}
