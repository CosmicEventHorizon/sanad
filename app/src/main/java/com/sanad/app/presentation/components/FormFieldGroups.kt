package com.sanad.app.presentation.components

import com.sanad.app.R

/** Presentation only: canonical field keys and saved values are never changed. */
data class FormFieldGroup(
    val id: String,
    val title: Int,
    val keys: List<String> = emptyList(),
    val children: List<FormFieldGroup> = emptyList(),
    val number: Int? = null,
) {
    val allKeys: List<String> get() = keys + children.flatMap { it.allKeys }
}

object FormFieldGroups {
    fun structural(key: String) = key.substringAfterLast('.') in setOf("visit_number", "delivery_number", "anomaly_type")

    fun build(formType: String, keys: Collection<String>): List<FormFieldGroup> {
        val remaining=keys.filter { it!="cin" && !structural(it) }.toMutableList()
        val groups=mutableListOf<FormFieldGroup>()
        fun add(id: String, title: Int, predicate: (String)->Boolean) {
            val selected=remaining.filter(predicate)
            if(selected.isNotEmpty()) { groups+=FormFieldGroup(id,title,selected);remaining.removeAll(selected.toSet()) }
        }
        fun named(id: String, title: Int, vararg names: String) = add(id,title) { it in names }
        fun prefixed(id: String, title: Int, vararg prefixes: String) = add(id,title) { key -> prefixes.any { key.startsWith(it) } }
        fun table(table: String, title: Int, rowTitle: Int, count: Int, visitSections: Boolean = false) {
            val rows=(0 until count).mapNotNull { index ->
                val prefix="$table[$index].";val selected=remaining.filter { it.startsWith(prefix) }
                if(selected.isEmpty())null else {
                    remaining.removeAll(selected.toSet())
                    if(visitSections) FormFieldGroup("$table[$index]",rowTitle,children=visitGroups(prefix,selected),number=index+1)
                    else FormFieldGroup("$table[$index]",if(table=="MotherHistoryPregnancyAnomaly") anomalyTitles[index] else rowTitle,selected,number=if(table=="MotherHistoryPregnancyAnomaly")null else index+1)
                }
            }
            if(visitSections)groups+=rows
            else if(rows.isNotEmpty())groups+=FormFieldGroup(table,title,children=rows)
        }
        when(formType) {
            "RecordDetails" -> {
                named("identification",R.string.review_identification,"form_number","parturient_name")
                named("facility",R.string.review_facility,"region","province","health_facility_name","health_facility_type","facility_mobility")
                prefixed("risk",R.string.review_pregnancy_risk,"high_risk_pregnancy","risk_factors_")
            }
            "MotherHistory" -> {
                named("personal",R.string.review_mother_details,"age_years","education_level","occupation","address","phone","spouse_name","spouse_occupation","consanguinity","desired_pregnancy")
                prefixed("family",R.string.review_family_history,"family_history_")
                prefixed("medical",R.string.review_medical_history,"woman_history_")
                named("obstetric",R.string.review_obstetric_history,"gravidity","parity","living_children")
                table("MotherHistoryPregnancyAnomaly",R.string.review_previous_pregnancies,R.string.review_previous_pregnancies,4)
                table("MotherHistoryDelivery",R.string.review_previous_deliveries,R.string.review_delivery_number,5)
                prefixed("prevention",R.string.review_vaccination_screening,"tetanus_","rubella_","hepatitis_b_","cervical_smear_")
            }
            "Pregnancy" -> {
                add("overview",R.string.review_pregnancy_overview) { !it.contains('.') }
                table("PregnancyVisit",R.string.review_visits,R.string.review_visit_number,9,visitSections=true)
            }
            "Delivery" -> {
                named("delivery",R.string.review_delivery_details,"patient_name","delivery_setting","facility_type","other_facility_type","qualified_attendant_present","other_attendant","delivery_date")
                named("mode",R.string.review_delivery_mode,"delivery_mode","instruments_forceps","instruments_vacuum","episiotomy","cesarean_indication")
                prefixed("complications",R.string.review_complications,"complications_present","complication_","other_complication")
                add("newborn",R.string.review_newborn) { true }
            }
            "MotherEarlyPP","MotherLatePP" -> {
                named("vitals",R.string.review_visit_measurements,"visit_timing","consultation_date","temperature_c","systolic_bp_mmhg","diastolic_bp_mmhg","pulse_bpm","weight_kg","conjunctiva_condition")
                prefixed("uterus",R.string.review_uterus_lochia,"uterine_","lochia_")
                prefixed("recovery",R.string.review_perineum_cesarean,"perineum_","sphincter_","cesarean_")
                prefixed("breast_calf",R.string.review_breasts_calves,"breast_conditions_","calf_findings_")
                prefixed("complications",R.string.review_complications,"complications_")
                named("treatment",R.string.review_treatment_followup,"medications_taken","iron_prescribed","vitamin_a_prescribed","other_treatment","next_appointment_date")
                add("planning",R.string.review_family_planning) { true }
            }
            "NeonateEarlyPN","NeonateLatePN" -> {
                named("vitals",R.string.review_visit_measurements,"consultation_date","age_days","temperature_c","weight_g","length_cm","head_circumference_cm","premature","small_for_gestational_age")
                named("feeding",R.string.review_feeding,"feeding_method","breastfeeding_evaluation")
                prefixed("danger",R.string.review_danger_signs,"danger_signs_","other_danger_sign")
                prefixed("trauma",R.string.review_trauma,"trauma_or_malformations_","other_trauma_or_malformation")
                prefixed("vaccines",R.string.review_vaccination,"vaccines_given_today_","vitamin_d_")
                prefixed("complications",R.string.review_complications,"complications_or_malformations_")
                add("care",R.string.review_care_followup) { true }
            }
        }
        if(remaining.isNotEmpty())groups+=FormFieldGroup("other",R.string.review_other_fields,remaining.toList())
        return groups
    }

    private val anomalyTitles=listOf(R.string.review_miscarriage,R.string.review_preterm,R.string.review_fetal_death,R.string.review_other_pregnancy)

    private fun visitGroups(prefix: String, keys: List<String>): List<FormFieldGroup> {
        val remaining=keys.toMutableList();val groups=mutableListOf<FormFieldGroup>()
        fun add(id: String, title: Int, vararg names: String) {
            val selected=remaining.filter { it.removePrefix(prefix) in names }
            if(selected.isNotEmpty()) { groups+=FormFieldGroup("$prefix$id",title,selected);remaining.removeAll(selected.toSet()) }
        }
        add("visit",R.string.visit_details,"appointment_date","attendance_date","outreach_visits","gestational_age_weeks")
        add("exam",R.string.review_examination,"weight_kg","systolic_bp_mmhg","diastolic_bp_mmhg","skeletal_abnormalities","conjunctiva_condition","breast_exam","edema")
        add("pregnancy",R.string.review_pregnancy_assessment,"active_fetal_movements","fundal_height_cm","fetal_heart_rate_bpm","speculum_exam","cervix_condition","fetal_presentation","pelvis_exam")
        add("screening",R.string.review_screening,"glycosuria","albuminuria","rubella_result","toxoplasmosis_result","syphilis_result","hepatitis_b_surface_antigen_result","hiv_result")
        add("blood",R.string.review_blood_tests,"hemoglobin_g_dl","platelets_per_ul","blood_glucose_g_l","irregular_antibody_screen_result")
        if(remaining.isNotEmpty())groups+=FormFieldGroup("${prefix}care",R.string.review_treatment_examiner,remaining.toList())
        return groups
    }
}
