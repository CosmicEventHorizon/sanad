package com.sanad.app.infrastructure.persistence.repository

import com.sanad.app.domain.schema.*
import com.sanad.app.infrastructure.persistence.entity.*
import com.sanad.app.infrastructure.persistence.dao.SchemaDao
import java.util.UUID

object FormRows {
    suspend fun write(dao: SchemaDao, type: FormType, recordId: String, values: Map<String,String>) {
        val v = FieldValues(values)
        when (type) {
            FormType.RecordDetails -> {
                dao.putRecordDetails(RecordDetailsEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    form_number = v.text("form_number"),
                    region = v.text("region"),
                    province = v.text("province"),
                    health_facility_name = v.text("health_facility_name"),
                    health_facility_type = v.text("health_facility_type")?.let { RecordDetailsHealthFacilityType.valueOf(it) },
                    facility_mobility = v.text("facility_mobility")?.let { RecordDetailsFacilityMobility.valueOf(it) },
                    parturient_name = v.text("parturient_name"),
                    high_risk_pregnancy = v.boolean("high_risk_pregnancy"),
                    risk_factors_anemia = v.boolean("risk_factors_anemia"),
                    risk_factors_metrorrhagia = v.boolean("risk_factors_metrorrhagia"),
                    risk_factors_hypertension = v.boolean("risk_factors_hypertension"),
                    risk_factors_infection = v.boolean("risk_factors_infection"),
                    risk_factors_diabetes = v.boolean("risk_factors_diabetes"),
                    risk_factors_preeclampsia = v.boolean("risk_factors_preeclampsia"),
                    risk_factors_cardiopathy = v.boolean("risk_factors_cardiopathy"),
                    risk_factors_eclampsia = v.boolean("risk_factors_eclampsia"),
                    risk_factors_other = v.text("risk_factors_other"),
                ))
            }
            FormType.MotherHistory -> {
                dao.putMotherHistory(MotherHistoryEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    age_years = v.integer("age_years"),
                    cin = v.text("cin") ?: error("Required field: cin"),
                    education_level = v.text("education_level"),
                    occupation = v.text("occupation"),
                    address = v.text("address"),
                    phone = v.text("phone"),
                    spouse_name = v.text("spouse_name"),
                    spouse_occupation = v.text("spouse_occupation"),
                    consanguinity = v.boolean("consanguinity"),
                    desired_pregnancy = v.boolean("desired_pregnancy"),
                    family_history_woman_family_hypertension = v.text("family_history_woman_family_hypertension"),
                    family_history_spouse_family_hypertension = v.text("family_history_spouse_family_hypertension"),
                    family_history_woman_family_diabetes = v.text("family_history_woman_family_diabetes"),
                    family_history_spouse_family_diabetes = v.text("family_history_spouse_family_diabetes"),
                    family_history_woman_family_hereditary_diseases = v.text("family_history_woman_family_hereditary_diseases"),
                    family_history_spouse_family_hereditary_diseases = v.text("family_history_spouse_family_hereditary_diseases"),
                    family_history_woman_family_malformations = v.text("family_history_woman_family_malformations"),
                    family_history_spouse_family_malformations = v.text("family_history_spouse_family_malformations"),
                    family_history_woman_family_allergies = v.text("family_history_woman_family_allergies"),
                    family_history_spouse_family_allergies = v.text("family_history_spouse_family_allergies"),
                    woman_history_medical = v.text("woman_history_medical"),
                    woman_history_surgical = v.text("woman_history_surgical"),
                    woman_history_gynecological = v.text("woman_history_gynecological"),
                    gravidity = v.integer("gravidity"),
                    parity = v.integer("parity"),
                    living_children = v.integer("living_children"),
                    tetanus_vaccination_dose_1 = v.boolean("tetanus_vaccination_dose_1"),
                    tetanus_vaccination_dose_2 = v.boolean("tetanus_vaccination_dose_2"),
                    tetanus_vaccination_dose_3 = v.boolean("tetanus_vaccination_dose_3"),
                    tetanus_vaccination_dose_4 = v.boolean("tetanus_vaccination_dose_4"),
                    tetanus_vaccination_dose_5 = v.boolean("tetanus_vaccination_dose_5"),
                    rubella_vaccinated = v.boolean("rubella_vaccinated"),
                    rubella_vaccination_date = v.date("rubella_vaccination_date"),
                    hepatitis_b_vaccinated = v.boolean("hepatitis_b_vaccinated"),
                    hepatitis_b_vaccination_date = v.date("hepatitis_b_vaccination_date"),
                    cervical_smear_or_via_result = v.text("cervical_smear_or_via_result"),
                ))
                dao.deleteMotherHistoryPregnancyAnomaly(recordId)
                for (index in 0 until 4) {
                    val prefix = "MotherHistoryPregnancyAnomaly[$index]."
                    if (values.none { (key,value) -> key.startsWith(prefix) && key.substringAfterLast('.') != "anomaly_type" && value.isNotBlank() }) continue
                    dao.putMotherHistoryPregnancyAnomaly(MotherHistoryPregnancyAnomalyEntity(
                        id = UUID.randomUUID().toString(),
                        record_id = recordId,
                        anomaly_type = listOf(MotherHistoryPregnancyAnomalyAnomalyType.MISCARRIAGE,MotherHistoryPregnancyAnomalyAnomalyType.PRETERM_DELIVERY,MotherHistoryPregnancyAnomalyAnomalyType.INTRAUTERINE_FETAL_DEATH,MotherHistoryPregnancyAnomalyAnomalyType.OTHER)[index],
                        count = v.integer(prefix + "count"),
                        date = v.date(prefix + "date"),
                        place = v.text(prefix + "place"),
                        gestational_age_weeks = v.decimal(prefix + "gestational_age_weeks"),
                        other_description = v.text(prefix + "other_description"),
                    ))
                }
                dao.deleteMotherHistoryDelivery(recordId)
                for (index in 0 until 5) {
                    val prefix = "MotherHistoryDelivery[$index]."
                    if (values.none { (key,value) -> key.startsWith(prefix) && key.substringAfterLast('.') != "delivery_number" && value.isNotBlank() }) continue
                    dao.putMotherHistoryDelivery(MotherHistoryDeliveryEntity(
                        id = UUID.randomUUID().toString(),
                        record_id = recordId,
                        delivery_number = (index + 1).toLong(),
                        date = v.date(prefix + "date"),
                        delivery_method = v.text(prefix + "delivery_method"),
                        cesarean_indication = v.text(prefix + "cesarean_indication"),
                        maternal_complication = v.text(prefix + "maternal_complication"),
                        newborn_weight_g = v.decimal(prefix + "newborn_weight_g"),
                        newborn_complication = v.text(prefix + "newborn_complication"),
                    ))
                }
            }
            FormType.Pregnancy -> {
                dao.putPregnancy(PregnancyEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    last_menstrual_period_date = v.date("last_menstrual_period_date"),
                    height_cm = v.decimal("height_cm"),
                    blood_group = v.text("blood_group")?.let { PregnancyBloodGroup.valueOf(it) },
                    rhesus_factor = v.text("rhesus_factor")?.let { PregnancyRhesusFactor.valueOf(it) },
                    expected_delivery_date = v.date("expected_delivery_date"),
                    post_term_date = v.date("post_term_date"),
                ))
                dao.deletePregnancyVisit(recordId)
                for (index in 0 until 9) {
                    val prefix = "PregnancyVisit[$index]."
                    if (values.none { (key,value) -> key.startsWith(prefix) && key.substringAfterLast('.') != "visit_number" && value.isNotBlank() }) continue
                    dao.putPregnancyVisit(PregnancyVisitEntity(
                        id = UUID.randomUUID().toString(),
                        record_id = recordId,
                        visit_number = (index + 1).toLong(),
                        appointment_date = v.date(prefix + "appointment_date"),
                        attendance_date = v.date(prefix + "attendance_date"),
                        outreach_visits = v.text(prefix + "outreach_visits"),
                        gestational_age_weeks = v.decimal(prefix + "gestational_age_weeks"),
                        weight_kg = v.decimal(prefix + "weight_kg"),
                        systolic_bp_mmhg = v.integer(prefix + "systolic_bp_mmhg"),
                        diastolic_bp_mmhg = v.integer(prefix + "diastolic_bp_mmhg"),
                        skeletal_abnormalities = v.text(prefix + "skeletal_abnormalities"),
                        conjunctiva_condition = v.text(prefix + "conjunctiva_condition"),
                        breast_exam = v.text(prefix + "breast_exam"),
                        edema = v.text(prefix + "edema"),
                        active_fetal_movements = v.text(prefix + "active_fetal_movements"),
                        fundal_height_cm = v.decimal(prefix + "fundal_height_cm"),
                        fetal_heart_rate_bpm = v.integer(prefix + "fetal_heart_rate_bpm"),
                        speculum_exam = v.text(prefix + "speculum_exam"),
                        cervix_condition = v.text(prefix + "cervix_condition"),
                        fetal_presentation = v.text(prefix + "fetal_presentation"),
                        pelvis_exam = v.text(prefix + "pelvis_exam"),
                        glycosuria = v.text(prefix + "glycosuria"),
                        albuminuria = v.text(prefix + "albuminuria"),
                        rubella_result = v.text(prefix + "rubella_result"),
                        toxoplasmosis_result = v.text(prefix + "toxoplasmosis_result"),
                        syphilis_result = v.text(prefix + "syphilis_result"),
                        hepatitis_b_surface_antigen_result = v.text(prefix + "hepatitis_b_surface_antigen_result"),
                        hiv_result = v.text(prefix + "hiv_result"),
                        hemoglobin_g_dl = v.decimal(prefix + "hemoglobin_g_dl"),
                        platelets_per_ul = v.integer(prefix + "platelets_per_ul"),
                        blood_glucose_g_l = v.decimal(prefix + "blood_glucose_g_l"),
                        irregular_antibody_screen_result = v.text(prefix + "irregular_antibody_screen_result"),
                        iron_given = v.text(prefix + "iron_given"),
                        examiner_role = v.text(prefix + "examiner_role"),
                    ))
                }
            }
            FormType.Delivery -> {
                dao.putDelivery(DeliveryEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    patient_name = v.text("patient_name"),
                    delivery_setting = v.text("delivery_setting")?.let { DeliveryDeliverySetting.valueOf(it) },
                    facility_type = v.text("facility_type")?.let { DeliveryFacilityType.valueOf(it) },
                    other_facility_type = v.text("other_facility_type"),
                    qualified_attendant_present = v.boolean("qualified_attendant_present"),
                    other_attendant = v.text("other_attendant"),
                    delivery_date = v.date("delivery_date"),
                    delivery_mode = v.text("delivery_mode")?.let { DeliveryDeliveryMode.valueOf(it) },
                    instruments_forceps = v.boolean("instruments_forceps"),
                    instruments_vacuum = v.boolean("instruments_vacuum"),
                    episiotomy = v.boolean("episiotomy"),
                    cesarean_indication = v.text("cesarean_indication"),
                    complications_present = v.boolean("complications_present"),
                    complication_timing_during_delivery = v.boolean("complication_timing_during_delivery"),
                    complication_timing_postpartum = v.boolean("complication_timing_postpartum"),
                    complication_types_preeclampsia = v.boolean("complication_types_preeclampsia"),
                    complication_types_eclampsia = v.boolean("complication_types_eclampsia"),
                    complication_types_hemorrhage = v.boolean("complication_types_hemorrhage"),
                    complication_types_infection = v.boolean("complication_types_infection"),
                    complication_types_other = v.boolean("complication_types_other"),
                    other_complication = v.text("other_complication"),
                    newborn_status = v.text("newborn_status")?.let { DeliveryNewbornStatus.valueOf(it) },
                    newborn_sex = v.text("newborn_sex"),
                    birth_weight_g = v.decimal("birth_weight_g"),
                    head_circumference_cm = v.decimal("head_circumference_cm"),
                    newborn_abnormality = v.text("newborn_abnormality"),
                    gestational_age_weeks = v.decimal("gestational_age_weeks"),
                ))
            }
            FormType.MotherEarlyPP -> {
                dao.putMotherEarlyPP(MotherEarlyPPEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    visit_timing = v.text("visit_timing")?.let { MotherEarlyPPVisitTiming.valueOf(it) },
                    consultation_date = v.date("consultation_date"),
                    temperature_c = v.decimal("temperature_c"),
                    systolic_bp_mmhg = v.integer("systolic_bp_mmhg"),
                    diastolic_bp_mmhg = v.integer("diastolic_bp_mmhg"),
                    pulse_bpm = v.integer("pulse_bpm"),
                    weight_kg = v.decimal("weight_kg"),
                    conjunctiva_condition = v.text("conjunctiva_condition")?.let { MotherEarlyPPConjunctivaCondition.valueOf(it) },
                    uterine_globe_present = v.boolean("uterine_globe_present"),
                    lochia_odorless = v.boolean("lochia_odorless"),
                    lochia_foul_smelling = v.boolean("lochia_foul_smelling"),
                    lochia_clear = v.boolean("lochia_clear"),
                    lochia_bloody = v.boolean("lochia_bloody"),
                    lochia_yellowish = v.boolean("lochia_yellowish"),
                    perineum_condition = v.text("perineum_condition")?.let { MotherEarlyPPPerineumCondition.valueOf(it) },
                    perineum_repaired = v.boolean("perineum_repaired"),
                    sphincter_condition = v.text("sphincter_condition")?.let { MotherEarlyPPSphincterCondition.valueOf(it) },
                    cesarean_performed = v.boolean("cesarean_performed"),
                    cesarean_scar_condition = v.text("cesarean_scar_condition"),
                    breast_conditions_normal = v.boolean("breast_conditions_normal"),
                    breast_conditions_lymphangitis = v.boolean("breast_conditions_lymphangitis"),
                    breast_conditions_mastitis_or_abscess = v.boolean("breast_conditions_mastitis_or_abscess"),
                    calf_findings_normal = v.boolean("calf_findings_normal"),
                    calf_findings_red = v.boolean("calf_findings_red"),
                    calf_findings_warm = v.boolean("calf_findings_warm"),
                    calf_findings_painful_dorsiflexion = v.boolean("calf_findings_painful_dorsiflexion"),
                    complications_present = v.boolean("complications_present"),
                    complications_hemorrhage = v.boolean("complications_hemorrhage"),
                    complications_breast_complication = v.boolean("complications_breast_complication"),
                    complications_infection = v.boolean("complications_infection"),
                    complications_anemia = v.boolean("complications_anemia"),
                    complications_eclampsia = v.boolean("complications_eclampsia"),
                    complications_other = v.boolean("complications_other"),
                    complications_phlebitis = v.boolean("complications_phlebitis"),
                    medications_taken = v.boolean("medications_taken"),
                    iron_prescribed = v.boolean("iron_prescribed"),
                    vitamin_a_prescribed = v.boolean("vitamin_a_prescribed"),
                    other_treatment = v.text("other_treatment"),
                    next_appointment_date = v.date("next_appointment_date"),
                    wants_family_planning = v.boolean("wants_family_planning"),
                    family_planning_method = v.text("family_planning_method")?.let { MotherEarlyPPFamilyPlanningMethod.valueOf(it) },
                    other_family_planning_method = v.text("other_family_planning_method"),
                    contraception_prescribed = v.boolean("contraception_prescribed"),
                    family_planning_referral = v.boolean("family_planning_referral"),
                    reason_declined_family_planning = v.text("reason_declined_family_planning"),
                ))
            }
            FormType.NeonateEarlyPN -> {
                dao.putNeonateEarlyPN(NeonateEarlyPNEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    consultation_date = v.date("consultation_date"),
                    age_days = v.integer("age_days"),
                    temperature_c = v.decimal("temperature_c"),
                    weight_g = v.decimal("weight_g"),
                    length_cm = v.decimal("length_cm"),
                    head_circumference_cm = v.decimal("head_circumference_cm"),
                    premature = v.boolean("premature"),
                    small_for_gestational_age = v.boolean("small_for_gestational_age"),
                    feeding_method = v.text("feeding_method")?.let { NeonateEarlyPNFeedingMethod.valueOf(it) },
                    danger_signs_convulsions = v.boolean("danger_signs_convulsions"),
                    danger_signs_refusal_to_feed = v.boolean("danger_signs_refusal_to_feed"),
                    danger_signs_hematemesis = v.boolean("danger_signs_hematemesis"),
                    danger_signs_melena = v.boolean("danger_signs_melena"),
                    danger_signs_diarrhea = v.boolean("danger_signs_diarrhea"),
                    danger_signs_jaundice = v.boolean("danger_signs_jaundice"),
                    danger_signs_subcostal_retractions = v.boolean("danger_signs_subcostal_retractions"),
                    danger_signs_cough = v.boolean("danger_signs_cough"),
                    danger_signs_abnormal_respiratory_rate = v.boolean("danger_signs_abnormal_respiratory_rate"),
                    danger_signs_fever = v.boolean("danger_signs_fever"),
                    danger_signs_hypothermia = v.boolean("danger_signs_hypothermia"),
                    danger_signs_other = v.boolean("danger_signs_other"),
                    other_danger_sign = v.text("other_danger_sign"),
                    trauma_or_malformations_caput_or_cephalohematoma = v.boolean("trauma_or_malformations_caput_or_cephalohematoma"),
                    trauma_or_malformations_congenital_hip_dislocation = v.boolean("trauma_or_malformations_congenital_hip_dislocation"),
                    trauma_or_malformations_reduced_limb_mobility = v.boolean("trauma_or_malformations_reduced_limb_mobility"),
                    trauma_or_malformations_other = v.boolean("trauma_or_malformations_other"),
                    other_trauma_or_malformation = v.text("other_trauma_or_malformation"),
                    breastfeeding_evaluation = v.text("breastfeeding_evaluation")?.let { NeonateEarlyPNBreastfeedingEvaluation.valueOf(it) },
                    vaccines_given_today_bcg = v.boolean("vaccines_given_today_bcg"),
                    vaccines_given_today_hepatitis_b = v.boolean("vaccines_given_today_hepatitis_b"),
                    vitamin_d_supplementation = v.boolean("vitamin_d_supplementation"),
                    complications_or_malformations_jaundice = v.boolean("complications_or_malformations_jaundice"),
                    complications_or_malformations_infection = v.boolean("complications_or_malformations_infection"),
                    complications_or_malformations_conjunctivitis = v.boolean("complications_or_malformations_conjunctivitis"),
                    complications_or_malformations_trauma = v.boolean("complications_or_malformations_trauma"),
                    complications_or_malformations_malformation = v.boolean("complications_or_malformations_malformation"),
                    complications_or_malformations_other = v.boolean("complications_or_malformations_other"),
                    examiner_role = v.text("examiner_role"),
                    decision = v.text("decision"),
                    treatment = v.text("treatment"),
                    transferred = v.boolean("transferred"),
                    referral_facility = v.text("referral_facility"),
                    advice_given = v.boolean("advice_given"),
                    follow_up_date = v.date("follow_up_date"),
                ))
            }
            FormType.MotherLatePP -> {
                dao.putMotherLatePP(MotherLatePPEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    visit_timing = v.text("visit_timing")?.let { MotherLatePPVisitTiming.valueOf(it) },
                    consultation_date = v.date("consultation_date"),
                    temperature_c = v.decimal("temperature_c"),
                    systolic_bp_mmhg = v.integer("systolic_bp_mmhg"),
                    diastolic_bp_mmhg = v.integer("diastolic_bp_mmhg"),
                    pulse_bpm = v.integer("pulse_bpm"),
                    weight_kg = v.decimal("weight_kg"),
                    conjunctiva_condition = v.text("conjunctiva_condition")?.let { MotherEarlyPPConjunctivaCondition.valueOf(it) },
                    uterine_globe_present = v.boolean("uterine_globe_present"),
                    lochia_odorless = v.boolean("lochia_odorless"),
                    lochia_foul_smelling = v.boolean("lochia_foul_smelling"),
                    lochia_clear = v.boolean("lochia_clear"),
                    lochia_bloody = v.boolean("lochia_bloody"),
                    lochia_yellowish = v.boolean("lochia_yellowish"),
                    perineum_condition = v.text("perineum_condition")?.let { MotherEarlyPPPerineumCondition.valueOf(it) },
                    perineum_repaired = v.boolean("perineum_repaired"),
                    sphincter_condition = v.text("sphincter_condition")?.let { MotherEarlyPPSphincterCondition.valueOf(it) },
                    cesarean_performed = v.boolean("cesarean_performed"),
                    cesarean_scar_condition = v.text("cesarean_scar_condition"),
                    breast_conditions_normal = v.boolean("breast_conditions_normal"),
                    breast_conditions_lymphangitis = v.boolean("breast_conditions_lymphangitis"),
                    breast_conditions_mastitis_or_abscess = v.boolean("breast_conditions_mastitis_or_abscess"),
                    calf_findings_normal = v.boolean("calf_findings_normal"),
                    calf_findings_red = v.boolean("calf_findings_red"),
                    calf_findings_warm = v.boolean("calf_findings_warm"),
                    calf_findings_painful_dorsiflexion = v.boolean("calf_findings_painful_dorsiflexion"),
                    complications_present = v.boolean("complications_present"),
                    complications_hemorrhage = v.boolean("complications_hemorrhage"),
                    complications_breast_complication = v.boolean("complications_breast_complication"),
                    complications_infection = v.boolean("complications_infection"),
                    complications_anemia = v.boolean("complications_anemia"),
                    complications_eclampsia = v.boolean("complications_eclampsia"),
                    complications_other = v.boolean("complications_other"),
                    complications_phlebitis = v.boolean("complications_phlebitis"),
                    medications_taken = v.boolean("medications_taken"),
                    iron_prescribed = v.boolean("iron_prescribed"),
                    vitamin_a_prescribed = v.boolean("vitamin_a_prescribed"),
                    other_treatment = v.text("other_treatment"),
                    next_appointment_date = v.date("next_appointment_date"),
                    wants_family_planning = v.boolean("wants_family_planning"),
                    family_planning_method = v.text("family_planning_method")?.let { MotherEarlyPPFamilyPlanningMethod.valueOf(it) },
                    other_family_planning_method = v.text("other_family_planning_method"),
                    contraception_prescribed = v.boolean("contraception_prescribed"),
                    family_planning_referral = v.boolean("family_planning_referral"),
                    reason_declined_family_planning = v.text("reason_declined_family_planning"),
                ))
            }
            FormType.NeonateLatePN -> {
                dao.putNeonateLatePN(NeonateLatePNEntity(
                    id = UUID.randomUUID().toString(),
                    record_id = recordId,
                    consultation_date = v.date("consultation_date"),
                    age_days = v.integer("age_days"),
                    temperature_c = v.decimal("temperature_c"),
                    weight_g = v.decimal("weight_g"),
                    length_cm = v.decimal("length_cm"),
                    head_circumference_cm = v.decimal("head_circumference_cm"),
                    premature = v.boolean("premature"),
                    small_for_gestational_age = v.boolean("small_for_gestational_age"),
                    feeding_method = v.text("feeding_method")?.let { NeonateEarlyPNFeedingMethod.valueOf(it) },
                    danger_signs_convulsions = v.boolean("danger_signs_convulsions"),
                    danger_signs_refusal_to_feed = v.boolean("danger_signs_refusal_to_feed"),
                    danger_signs_hematemesis = v.boolean("danger_signs_hematemesis"),
                    danger_signs_melena = v.boolean("danger_signs_melena"),
                    danger_signs_diarrhea = v.boolean("danger_signs_diarrhea"),
                    danger_signs_jaundice = v.boolean("danger_signs_jaundice"),
                    danger_signs_subcostal_retractions = v.boolean("danger_signs_subcostal_retractions"),
                    danger_signs_cough = v.boolean("danger_signs_cough"),
                    danger_signs_abnormal_respiratory_rate = v.boolean("danger_signs_abnormal_respiratory_rate"),
                    danger_signs_fever = v.boolean("danger_signs_fever"),
                    danger_signs_hypothermia = v.boolean("danger_signs_hypothermia"),
                    danger_signs_other = v.boolean("danger_signs_other"),
                    other_danger_sign = v.text("other_danger_sign"),
                    trauma_or_malformations_caput_or_cephalohematoma = v.boolean("trauma_or_malformations_caput_or_cephalohematoma"),
                    trauma_or_malformations_congenital_hip_dislocation = v.boolean("trauma_or_malformations_congenital_hip_dislocation"),
                    trauma_or_malformations_reduced_limb_mobility = v.boolean("trauma_or_malformations_reduced_limb_mobility"),
                    trauma_or_malformations_other = v.boolean("trauma_or_malformations_other"),
                    other_trauma_or_malformation = v.text("other_trauma_or_malformation"),
                    breastfeeding_evaluation = v.text("breastfeeding_evaluation")?.let { NeonateEarlyPNBreastfeedingEvaluation.valueOf(it) },
                    vaccines_given_today_bcg = v.boolean("vaccines_given_today_bcg"),
                    vaccines_given_today_hepatitis_b = v.boolean("vaccines_given_today_hepatitis_b"),
                    vitamin_d_supplementation = v.boolean("vitamin_d_supplementation"),
                    complications_or_malformations_jaundice = v.boolean("complications_or_malformations_jaundice"),
                    complications_or_malformations_infection = v.boolean("complications_or_malformations_infection"),
                    complications_or_malformations_conjunctivitis = v.boolean("complications_or_malformations_conjunctivitis"),
                    complications_or_malformations_trauma = v.boolean("complications_or_malformations_trauma"),
                    complications_or_malformations_malformation = v.boolean("complications_or_malformations_malformation"),
                    complications_or_malformations_other = v.boolean("complications_or_malformations_other"),
                    examiner_role = v.text("examiner_role"),
                    decision = v.text("decision"),
                    treatment = v.text("treatment"),
                    transferred = v.boolean("transferred"),
                    referral_facility = v.text("referral_facility"),
                    advice_given = v.boolean("advice_given"),
                    follow_up_date = v.date("follow_up_date"),
                ))
            }
        }
    }
    suspend fun read(dao: SchemaDao, type: FormType, recordId: String): Map<String,String> = buildMap {
        when(type) {
            FormType.RecordDetails -> {
                dao.getRecordDetails(recordId)?.let { row ->
                    put("form_number", row.form_number?.toString().orEmpty())
                    put("region", row.region?.toString().orEmpty())
                    put("province", row.province?.toString().orEmpty())
                    put("health_facility_name", row.health_facility_name?.toString().orEmpty())
                    put("health_facility_type", row.health_facility_type?.name?.toString().orEmpty())
                    put("facility_mobility", row.facility_mobility?.name?.toString().orEmpty())
                    put("parturient_name", row.parturient_name?.toString().orEmpty())
                    put("high_risk_pregnancy", row.high_risk_pregnancy?.toString().orEmpty())
                    put("risk_factors_anemia", row.risk_factors_anemia?.toString().orEmpty())
                    put("risk_factors_metrorrhagia", row.risk_factors_metrorrhagia?.toString().orEmpty())
                    put("risk_factors_hypertension", row.risk_factors_hypertension?.toString().orEmpty())
                    put("risk_factors_infection", row.risk_factors_infection?.toString().orEmpty())
                    put("risk_factors_diabetes", row.risk_factors_diabetes?.toString().orEmpty())
                    put("risk_factors_preeclampsia", row.risk_factors_preeclampsia?.toString().orEmpty())
                    put("risk_factors_cardiopathy", row.risk_factors_cardiopathy?.toString().orEmpty())
                    put("risk_factors_eclampsia", row.risk_factors_eclampsia?.toString().orEmpty())
                    put("risk_factors_other", row.risk_factors_other?.toString().orEmpty())
                }
            }
            FormType.MotherHistory -> {
                dao.getMotherHistory(recordId)?.let { row ->
                    put("age_years", row.age_years?.toString().orEmpty())
                    put("cin", row.cin?.toString().orEmpty())
                    put("education_level", row.education_level?.toString().orEmpty())
                    put("occupation", row.occupation?.toString().orEmpty())
                    put("address", row.address?.toString().orEmpty())
                    put("phone", row.phone?.toString().orEmpty())
                    put("spouse_name", row.spouse_name?.toString().orEmpty())
                    put("spouse_occupation", row.spouse_occupation?.toString().orEmpty())
                    put("consanguinity", row.consanguinity?.toString().orEmpty())
                    put("desired_pregnancy", row.desired_pregnancy?.toString().orEmpty())
                    put("family_history_woman_family_hypertension", row.family_history_woman_family_hypertension?.toString().orEmpty())
                    put("family_history_spouse_family_hypertension", row.family_history_spouse_family_hypertension?.toString().orEmpty())
                    put("family_history_woman_family_diabetes", row.family_history_woman_family_diabetes?.toString().orEmpty())
                    put("family_history_spouse_family_diabetes", row.family_history_spouse_family_diabetes?.toString().orEmpty())
                    put("family_history_woman_family_hereditary_diseases", row.family_history_woman_family_hereditary_diseases?.toString().orEmpty())
                    put("family_history_spouse_family_hereditary_diseases", row.family_history_spouse_family_hereditary_diseases?.toString().orEmpty())
                    put("family_history_woman_family_malformations", row.family_history_woman_family_malformations?.toString().orEmpty())
                    put("family_history_spouse_family_malformations", row.family_history_spouse_family_malformations?.toString().orEmpty())
                    put("family_history_woman_family_allergies", row.family_history_woman_family_allergies?.toString().orEmpty())
                    put("family_history_spouse_family_allergies", row.family_history_spouse_family_allergies?.toString().orEmpty())
                    put("woman_history_medical", row.woman_history_medical?.toString().orEmpty())
                    put("woman_history_surgical", row.woman_history_surgical?.toString().orEmpty())
                    put("woman_history_gynecological", row.woman_history_gynecological?.toString().orEmpty())
                    put("gravidity", row.gravidity?.toString().orEmpty())
                    put("parity", row.parity?.toString().orEmpty())
                    put("living_children", row.living_children?.toString().orEmpty())
                    put("tetanus_vaccination_dose_1", row.tetanus_vaccination_dose_1?.toString().orEmpty())
                    put("tetanus_vaccination_dose_2", row.tetanus_vaccination_dose_2?.toString().orEmpty())
                    put("tetanus_vaccination_dose_3", row.tetanus_vaccination_dose_3?.toString().orEmpty())
                    put("tetanus_vaccination_dose_4", row.tetanus_vaccination_dose_4?.toString().orEmpty())
                    put("tetanus_vaccination_dose_5", row.tetanus_vaccination_dose_5?.toString().orEmpty())
                    put("rubella_vaccinated", row.rubella_vaccinated?.toString().orEmpty())
                    put("rubella_vaccination_date", row.rubella_vaccination_date?.toString().orEmpty())
                    put("hepatitis_b_vaccinated", row.hepatitis_b_vaccinated?.toString().orEmpty())
                    put("hepatitis_b_vaccination_date", row.hepatitis_b_vaccination_date?.toString().orEmpty())
                    put("cervical_smear_or_via_result", row.cervical_smear_or_via_result?.toString().orEmpty())
                }
                dao.getMotherHistoryPregnancyAnomaly(recordId).sortedBy { it.anomaly_type.ordinal }.forEach { row ->
                    val index = row.anomaly_type.ordinal
                    put("MotherHistoryPregnancyAnomaly[$index].anomaly_type", row.anomaly_type.name.toString())
                    put("MotherHistoryPregnancyAnomaly[$index].count", row.count?.toString().orEmpty())
                    put("MotherHistoryPregnancyAnomaly[$index].date", row.date?.toString().orEmpty())
                    put("MotherHistoryPregnancyAnomaly[$index].place", row.place?.toString().orEmpty())
                    put("MotherHistoryPregnancyAnomaly[$index].gestational_age_weeks", row.gestational_age_weeks?.toString().orEmpty())
                    put("MotherHistoryPregnancyAnomaly[$index].other_description", row.other_description?.toString().orEmpty())
                }
                dao.getMotherHistoryDelivery(recordId).sortedBy { it.delivery_number }.forEach { row ->
                    val index = row.delivery_number.toInt() - 1
                    put("MotherHistoryDelivery[$index].delivery_number", row.delivery_number.toString())
                    put("MotherHistoryDelivery[$index].date", row.date?.toString().orEmpty())
                    put("MotherHistoryDelivery[$index].delivery_method", row.delivery_method?.toString().orEmpty())
                    put("MotherHistoryDelivery[$index].cesarean_indication", row.cesarean_indication?.toString().orEmpty())
                    put("MotherHistoryDelivery[$index].maternal_complication", row.maternal_complication?.toString().orEmpty())
                    put("MotherHistoryDelivery[$index].newborn_weight_g", row.newborn_weight_g?.toString().orEmpty())
                    put("MotherHistoryDelivery[$index].newborn_complication", row.newborn_complication?.toString().orEmpty())
                }
            }
            FormType.Pregnancy -> {
                dao.getPregnancy(recordId)?.let { row ->
                    put("last_menstrual_period_date", row.last_menstrual_period_date?.toString().orEmpty())
                    put("height_cm", row.height_cm?.toString().orEmpty())
                    put("blood_group", row.blood_group?.name?.toString().orEmpty())
                    put("rhesus_factor", row.rhesus_factor?.name?.toString().orEmpty())
                    put("expected_delivery_date", row.expected_delivery_date?.toString().orEmpty())
                    put("post_term_date", row.post_term_date?.toString().orEmpty())
                }
                dao.getPregnancyVisit(recordId).sortedBy { it.visit_number }.forEach { row ->
                    val index = row.visit_number.toInt() - 1
                    put("PregnancyVisit[$index].visit_number", row.visit_number.toString())
                    put("PregnancyVisit[$index].appointment_date", row.appointment_date?.toString().orEmpty())
                    put("PregnancyVisit[$index].attendance_date", row.attendance_date?.toString().orEmpty())
                    put("PregnancyVisit[$index].outreach_visits", row.outreach_visits?.toString().orEmpty())
                    put("PregnancyVisit[$index].gestational_age_weeks", row.gestational_age_weeks?.toString().orEmpty())
                    put("PregnancyVisit[$index].weight_kg", row.weight_kg?.toString().orEmpty())
                    put("PregnancyVisit[$index].systolic_bp_mmhg", row.systolic_bp_mmhg?.toString().orEmpty())
                    put("PregnancyVisit[$index].diastolic_bp_mmhg", row.diastolic_bp_mmhg?.toString().orEmpty())
                    put("PregnancyVisit[$index].skeletal_abnormalities", row.skeletal_abnormalities?.toString().orEmpty())
                    put("PregnancyVisit[$index].conjunctiva_condition", row.conjunctiva_condition?.toString().orEmpty())
                    put("PregnancyVisit[$index].breast_exam", row.breast_exam?.toString().orEmpty())
                    put("PregnancyVisit[$index].edema", row.edema?.toString().orEmpty())
                    put("PregnancyVisit[$index].active_fetal_movements", row.active_fetal_movements?.toString().orEmpty())
                    put("PregnancyVisit[$index].fundal_height_cm", row.fundal_height_cm?.toString().orEmpty())
                    put("PregnancyVisit[$index].fetal_heart_rate_bpm", row.fetal_heart_rate_bpm?.toString().orEmpty())
                    put("PregnancyVisit[$index].speculum_exam", row.speculum_exam?.toString().orEmpty())
                    put("PregnancyVisit[$index].cervix_condition", row.cervix_condition?.toString().orEmpty())
                    put("PregnancyVisit[$index].fetal_presentation", row.fetal_presentation?.toString().orEmpty())
                    put("PregnancyVisit[$index].pelvis_exam", row.pelvis_exam?.toString().orEmpty())
                    put("PregnancyVisit[$index].glycosuria", row.glycosuria?.toString().orEmpty())
                    put("PregnancyVisit[$index].albuminuria", row.albuminuria?.toString().orEmpty())
                    put("PregnancyVisit[$index].rubella_result", row.rubella_result?.toString().orEmpty())
                    put("PregnancyVisit[$index].toxoplasmosis_result", row.toxoplasmosis_result?.toString().orEmpty())
                    put("PregnancyVisit[$index].syphilis_result", row.syphilis_result?.toString().orEmpty())
                    put("PregnancyVisit[$index].hepatitis_b_surface_antigen_result", row.hepatitis_b_surface_antigen_result?.toString().orEmpty())
                    put("PregnancyVisit[$index].hiv_result", row.hiv_result?.toString().orEmpty())
                    put("PregnancyVisit[$index].hemoglobin_g_dl", row.hemoglobin_g_dl?.toString().orEmpty())
                    put("PregnancyVisit[$index].platelets_per_ul", row.platelets_per_ul?.toString().orEmpty())
                    put("PregnancyVisit[$index].blood_glucose_g_l", row.blood_glucose_g_l?.toString().orEmpty())
                    put("PregnancyVisit[$index].irregular_antibody_screen_result", row.irregular_antibody_screen_result?.toString().orEmpty())
                    put("PregnancyVisit[$index].iron_given", row.iron_given?.toString().orEmpty())
                    put("PregnancyVisit[$index].examiner_role", row.examiner_role?.toString().orEmpty())
                }
            }
            FormType.Delivery -> {
                dao.getDelivery(recordId)?.let { row ->
                    put("patient_name", row.patient_name?.toString().orEmpty())
                    put("delivery_setting", row.delivery_setting?.name?.toString().orEmpty())
                    put("facility_type", row.facility_type?.name?.toString().orEmpty())
                    put("other_facility_type", row.other_facility_type?.toString().orEmpty())
                    put("qualified_attendant_present", row.qualified_attendant_present?.toString().orEmpty())
                    put("other_attendant", row.other_attendant?.toString().orEmpty())
                    put("delivery_date", row.delivery_date?.toString().orEmpty())
                    put("delivery_mode", row.delivery_mode?.name?.toString().orEmpty())
                    put("instruments_forceps", row.instruments_forceps?.toString().orEmpty())
                    put("instruments_vacuum", row.instruments_vacuum?.toString().orEmpty())
                    put("episiotomy", row.episiotomy?.toString().orEmpty())
                    put("cesarean_indication", row.cesarean_indication?.toString().orEmpty())
                    put("complications_present", row.complications_present?.toString().orEmpty())
                    put("complication_timing_during_delivery", row.complication_timing_during_delivery?.toString().orEmpty())
                    put("complication_timing_postpartum", row.complication_timing_postpartum?.toString().orEmpty())
                    put("complication_types_preeclampsia", row.complication_types_preeclampsia?.toString().orEmpty())
                    put("complication_types_eclampsia", row.complication_types_eclampsia?.toString().orEmpty())
                    put("complication_types_hemorrhage", row.complication_types_hemorrhage?.toString().orEmpty())
                    put("complication_types_infection", row.complication_types_infection?.toString().orEmpty())
                    put("complication_types_other", row.complication_types_other?.toString().orEmpty())
                    put("other_complication", row.other_complication?.toString().orEmpty())
                    put("newborn_status", row.newborn_status?.name?.toString().orEmpty())
                    put("newborn_sex", row.newborn_sex?.toString().orEmpty())
                    put("birth_weight_g", row.birth_weight_g?.toString().orEmpty())
                    put("head_circumference_cm", row.head_circumference_cm?.toString().orEmpty())
                    put("newborn_abnormality", row.newborn_abnormality?.toString().orEmpty())
                    put("gestational_age_weeks", row.gestational_age_weeks?.toString().orEmpty())
                }
            }
            FormType.MotherEarlyPP -> {
                dao.getMotherEarlyPP(recordId)?.let { row ->
                    put("visit_timing", row.visit_timing?.name?.toString().orEmpty())
                    put("consultation_date", row.consultation_date?.toString().orEmpty())
                    put("temperature_c", row.temperature_c?.toString().orEmpty())
                    put("systolic_bp_mmhg", row.systolic_bp_mmhg?.toString().orEmpty())
                    put("diastolic_bp_mmhg", row.diastolic_bp_mmhg?.toString().orEmpty())
                    put("pulse_bpm", row.pulse_bpm?.toString().orEmpty())
                    put("weight_kg", row.weight_kg?.toString().orEmpty())
                    put("conjunctiva_condition", row.conjunctiva_condition?.name?.toString().orEmpty())
                    put("uterine_globe_present", row.uterine_globe_present?.toString().orEmpty())
                    put("lochia_odorless", row.lochia_odorless?.toString().orEmpty())
                    put("lochia_foul_smelling", row.lochia_foul_smelling?.toString().orEmpty())
                    put("lochia_clear", row.lochia_clear?.toString().orEmpty())
                    put("lochia_bloody", row.lochia_bloody?.toString().orEmpty())
                    put("lochia_yellowish", row.lochia_yellowish?.toString().orEmpty())
                    put("perineum_condition", row.perineum_condition?.name?.toString().orEmpty())
                    put("perineum_repaired", row.perineum_repaired?.toString().orEmpty())
                    put("sphincter_condition", row.sphincter_condition?.name?.toString().orEmpty())
                    put("cesarean_performed", row.cesarean_performed?.toString().orEmpty())
                    put("cesarean_scar_condition", row.cesarean_scar_condition?.toString().orEmpty())
                    put("breast_conditions_normal", row.breast_conditions_normal?.toString().orEmpty())
                    put("breast_conditions_lymphangitis", row.breast_conditions_lymphangitis?.toString().orEmpty())
                    put("breast_conditions_mastitis_or_abscess", row.breast_conditions_mastitis_or_abscess?.toString().orEmpty())
                    put("calf_findings_normal", row.calf_findings_normal?.toString().orEmpty())
                    put("calf_findings_red", row.calf_findings_red?.toString().orEmpty())
                    put("calf_findings_warm", row.calf_findings_warm?.toString().orEmpty())
                    put("calf_findings_painful_dorsiflexion", row.calf_findings_painful_dorsiflexion?.toString().orEmpty())
                    put("complications_present", row.complications_present?.toString().orEmpty())
                    put("complications_hemorrhage", row.complications_hemorrhage?.toString().orEmpty())
                    put("complications_breast_complication", row.complications_breast_complication?.toString().orEmpty())
                    put("complications_infection", row.complications_infection?.toString().orEmpty())
                    put("complications_anemia", row.complications_anemia?.toString().orEmpty())
                    put("complications_eclampsia", row.complications_eclampsia?.toString().orEmpty())
                    put("complications_other", row.complications_other?.toString().orEmpty())
                    put("complications_phlebitis", row.complications_phlebitis?.toString().orEmpty())
                    put("medications_taken", row.medications_taken?.toString().orEmpty())
                    put("iron_prescribed", row.iron_prescribed?.toString().orEmpty())
                    put("vitamin_a_prescribed", row.vitamin_a_prescribed?.toString().orEmpty())
                    put("other_treatment", row.other_treatment?.toString().orEmpty())
                    put("next_appointment_date", row.next_appointment_date?.toString().orEmpty())
                    put("wants_family_planning", row.wants_family_planning?.toString().orEmpty())
                    put("family_planning_method", row.family_planning_method?.name?.toString().orEmpty())
                    put("other_family_planning_method", row.other_family_planning_method?.toString().orEmpty())
                    put("contraception_prescribed", row.contraception_prescribed?.toString().orEmpty())
                    put("family_planning_referral", row.family_planning_referral?.toString().orEmpty())
                    put("reason_declined_family_planning", row.reason_declined_family_planning?.toString().orEmpty())
                }
            }
            FormType.NeonateEarlyPN -> {
                dao.getNeonateEarlyPN(recordId)?.let { row ->
                    put("consultation_date", row.consultation_date?.toString().orEmpty())
                    put("age_days", row.age_days?.toString().orEmpty())
                    put("temperature_c", row.temperature_c?.toString().orEmpty())
                    put("weight_g", row.weight_g?.toString().orEmpty())
                    put("length_cm", row.length_cm?.toString().orEmpty())
                    put("head_circumference_cm", row.head_circumference_cm?.toString().orEmpty())
                    put("premature", row.premature?.toString().orEmpty())
                    put("small_for_gestational_age", row.small_for_gestational_age?.toString().orEmpty())
                    put("feeding_method", row.feeding_method?.name?.toString().orEmpty())
                    put("danger_signs_convulsions", row.danger_signs_convulsions?.toString().orEmpty())
                    put("danger_signs_refusal_to_feed", row.danger_signs_refusal_to_feed?.toString().orEmpty())
                    put("danger_signs_hematemesis", row.danger_signs_hematemesis?.toString().orEmpty())
                    put("danger_signs_melena", row.danger_signs_melena?.toString().orEmpty())
                    put("danger_signs_diarrhea", row.danger_signs_diarrhea?.toString().orEmpty())
                    put("danger_signs_jaundice", row.danger_signs_jaundice?.toString().orEmpty())
                    put("danger_signs_subcostal_retractions", row.danger_signs_subcostal_retractions?.toString().orEmpty())
                    put("danger_signs_cough", row.danger_signs_cough?.toString().orEmpty())
                    put("danger_signs_abnormal_respiratory_rate", row.danger_signs_abnormal_respiratory_rate?.toString().orEmpty())
                    put("danger_signs_fever", row.danger_signs_fever?.toString().orEmpty())
                    put("danger_signs_hypothermia", row.danger_signs_hypothermia?.toString().orEmpty())
                    put("danger_signs_other", row.danger_signs_other?.toString().orEmpty())
                    put("other_danger_sign", row.other_danger_sign?.toString().orEmpty())
                    put("trauma_or_malformations_caput_or_cephalohematoma", row.trauma_or_malformations_caput_or_cephalohematoma?.toString().orEmpty())
                    put("trauma_or_malformations_congenital_hip_dislocation", row.trauma_or_malformations_congenital_hip_dislocation?.toString().orEmpty())
                    put("trauma_or_malformations_reduced_limb_mobility", row.trauma_or_malformations_reduced_limb_mobility?.toString().orEmpty())
                    put("trauma_or_malformations_other", row.trauma_or_malformations_other?.toString().orEmpty())
                    put("other_trauma_or_malformation", row.other_trauma_or_malformation?.toString().orEmpty())
                    put("breastfeeding_evaluation", row.breastfeeding_evaluation?.name?.toString().orEmpty())
                    put("vaccines_given_today_bcg", row.vaccines_given_today_bcg?.toString().orEmpty())
                    put("vaccines_given_today_hepatitis_b", row.vaccines_given_today_hepatitis_b?.toString().orEmpty())
                    put("vitamin_d_supplementation", row.vitamin_d_supplementation?.toString().orEmpty())
                    put("complications_or_malformations_jaundice", row.complications_or_malformations_jaundice?.toString().orEmpty())
                    put("complications_or_malformations_infection", row.complications_or_malformations_infection?.toString().orEmpty())
                    put("complications_or_malformations_conjunctivitis", row.complications_or_malformations_conjunctivitis?.toString().orEmpty())
                    put("complications_or_malformations_trauma", row.complications_or_malformations_trauma?.toString().orEmpty())
                    put("complications_or_malformations_malformation", row.complications_or_malformations_malformation?.toString().orEmpty())
                    put("complications_or_malformations_other", row.complications_or_malformations_other?.toString().orEmpty())
                    put("examiner_role", row.examiner_role?.toString().orEmpty())
                    put("decision", row.decision?.toString().orEmpty())
                    put("treatment", row.treatment?.toString().orEmpty())
                    put("transferred", row.transferred?.toString().orEmpty())
                    put("referral_facility", row.referral_facility?.toString().orEmpty())
                    put("advice_given", row.advice_given?.toString().orEmpty())
                    put("follow_up_date", row.follow_up_date?.toString().orEmpty())
                }
            }
            FormType.MotherLatePP -> {
                dao.getMotherLatePP(recordId)?.let { row ->
                    put("visit_timing", row.visit_timing?.name?.toString().orEmpty())
                    put("consultation_date", row.consultation_date?.toString().orEmpty())
                    put("temperature_c", row.temperature_c?.toString().orEmpty())
                    put("systolic_bp_mmhg", row.systolic_bp_mmhg?.toString().orEmpty())
                    put("diastolic_bp_mmhg", row.diastolic_bp_mmhg?.toString().orEmpty())
                    put("pulse_bpm", row.pulse_bpm?.toString().orEmpty())
                    put("weight_kg", row.weight_kg?.toString().orEmpty())
                    put("conjunctiva_condition", row.conjunctiva_condition?.name?.toString().orEmpty())
                    put("uterine_globe_present", row.uterine_globe_present?.toString().orEmpty())
                    put("lochia_odorless", row.lochia_odorless?.toString().orEmpty())
                    put("lochia_foul_smelling", row.lochia_foul_smelling?.toString().orEmpty())
                    put("lochia_clear", row.lochia_clear?.toString().orEmpty())
                    put("lochia_bloody", row.lochia_bloody?.toString().orEmpty())
                    put("lochia_yellowish", row.lochia_yellowish?.toString().orEmpty())
                    put("perineum_condition", row.perineum_condition?.name?.toString().orEmpty())
                    put("perineum_repaired", row.perineum_repaired?.toString().orEmpty())
                    put("sphincter_condition", row.sphincter_condition?.name?.toString().orEmpty())
                    put("cesarean_performed", row.cesarean_performed?.toString().orEmpty())
                    put("cesarean_scar_condition", row.cesarean_scar_condition?.toString().orEmpty())
                    put("breast_conditions_normal", row.breast_conditions_normal?.toString().orEmpty())
                    put("breast_conditions_lymphangitis", row.breast_conditions_lymphangitis?.toString().orEmpty())
                    put("breast_conditions_mastitis_or_abscess", row.breast_conditions_mastitis_or_abscess?.toString().orEmpty())
                    put("calf_findings_normal", row.calf_findings_normal?.toString().orEmpty())
                    put("calf_findings_red", row.calf_findings_red?.toString().orEmpty())
                    put("calf_findings_warm", row.calf_findings_warm?.toString().orEmpty())
                    put("calf_findings_painful_dorsiflexion", row.calf_findings_painful_dorsiflexion?.toString().orEmpty())
                    put("complications_present", row.complications_present?.toString().orEmpty())
                    put("complications_hemorrhage", row.complications_hemorrhage?.toString().orEmpty())
                    put("complications_breast_complication", row.complications_breast_complication?.toString().orEmpty())
                    put("complications_infection", row.complications_infection?.toString().orEmpty())
                    put("complications_anemia", row.complications_anemia?.toString().orEmpty())
                    put("complications_eclampsia", row.complications_eclampsia?.toString().orEmpty())
                    put("complications_other", row.complications_other?.toString().orEmpty())
                    put("complications_phlebitis", row.complications_phlebitis?.toString().orEmpty())
                    put("medications_taken", row.medications_taken?.toString().orEmpty())
                    put("iron_prescribed", row.iron_prescribed?.toString().orEmpty())
                    put("vitamin_a_prescribed", row.vitamin_a_prescribed?.toString().orEmpty())
                    put("other_treatment", row.other_treatment?.toString().orEmpty())
                    put("next_appointment_date", row.next_appointment_date?.toString().orEmpty())
                    put("wants_family_planning", row.wants_family_planning?.toString().orEmpty())
                    put("family_planning_method", row.family_planning_method?.name?.toString().orEmpty())
                    put("other_family_planning_method", row.other_family_planning_method?.toString().orEmpty())
                    put("contraception_prescribed", row.contraception_prescribed?.toString().orEmpty())
                    put("family_planning_referral", row.family_planning_referral?.toString().orEmpty())
                    put("reason_declined_family_planning", row.reason_declined_family_planning?.toString().orEmpty())
                }
            }
            FormType.NeonateLatePN -> {
                dao.getNeonateLatePN(recordId)?.let { row ->
                    put("consultation_date", row.consultation_date?.toString().orEmpty())
                    put("age_days", row.age_days?.toString().orEmpty())
                    put("temperature_c", row.temperature_c?.toString().orEmpty())
                    put("weight_g", row.weight_g?.toString().orEmpty())
                    put("length_cm", row.length_cm?.toString().orEmpty())
                    put("head_circumference_cm", row.head_circumference_cm?.toString().orEmpty())
                    put("premature", row.premature?.toString().orEmpty())
                    put("small_for_gestational_age", row.small_for_gestational_age?.toString().orEmpty())
                    put("feeding_method", row.feeding_method?.name?.toString().orEmpty())
                    put("danger_signs_convulsions", row.danger_signs_convulsions?.toString().orEmpty())
                    put("danger_signs_refusal_to_feed", row.danger_signs_refusal_to_feed?.toString().orEmpty())
                    put("danger_signs_hematemesis", row.danger_signs_hematemesis?.toString().orEmpty())
                    put("danger_signs_melena", row.danger_signs_melena?.toString().orEmpty())
                    put("danger_signs_diarrhea", row.danger_signs_diarrhea?.toString().orEmpty())
                    put("danger_signs_jaundice", row.danger_signs_jaundice?.toString().orEmpty())
                    put("danger_signs_subcostal_retractions", row.danger_signs_subcostal_retractions?.toString().orEmpty())
                    put("danger_signs_cough", row.danger_signs_cough?.toString().orEmpty())
                    put("danger_signs_abnormal_respiratory_rate", row.danger_signs_abnormal_respiratory_rate?.toString().orEmpty())
                    put("danger_signs_fever", row.danger_signs_fever?.toString().orEmpty())
                    put("danger_signs_hypothermia", row.danger_signs_hypothermia?.toString().orEmpty())
                    put("danger_signs_other", row.danger_signs_other?.toString().orEmpty())
                    put("other_danger_sign", row.other_danger_sign?.toString().orEmpty())
                    put("trauma_or_malformations_caput_or_cephalohematoma", row.trauma_or_malformations_caput_or_cephalohematoma?.toString().orEmpty())
                    put("trauma_or_malformations_congenital_hip_dislocation", row.trauma_or_malformations_congenital_hip_dislocation?.toString().orEmpty())
                    put("trauma_or_malformations_reduced_limb_mobility", row.trauma_or_malformations_reduced_limb_mobility?.toString().orEmpty())
                    put("trauma_or_malformations_other", row.trauma_or_malformations_other?.toString().orEmpty())
                    put("other_trauma_or_malformation", row.other_trauma_or_malformation?.toString().orEmpty())
                    put("breastfeeding_evaluation", row.breastfeeding_evaluation?.name?.toString().orEmpty())
                    put("vaccines_given_today_bcg", row.vaccines_given_today_bcg?.toString().orEmpty())
                    put("vaccines_given_today_hepatitis_b", row.vaccines_given_today_hepatitis_b?.toString().orEmpty())
                    put("vitamin_d_supplementation", row.vitamin_d_supplementation?.toString().orEmpty())
                    put("complications_or_malformations_jaundice", row.complications_or_malformations_jaundice?.toString().orEmpty())
                    put("complications_or_malformations_infection", row.complications_or_malformations_infection?.toString().orEmpty())
                    put("complications_or_malformations_conjunctivitis", row.complications_or_malformations_conjunctivitis?.toString().orEmpty())
                    put("complications_or_malformations_trauma", row.complications_or_malformations_trauma?.toString().orEmpty())
                    put("complications_or_malformations_malformation", row.complications_or_malformations_malformation?.toString().orEmpty())
                    put("complications_or_malformations_other", row.complications_or_malformations_other?.toString().orEmpty())
                    put("examiner_role", row.examiner_role?.toString().orEmpty())
                    put("decision", row.decision?.toString().orEmpty())
                    put("treatment", row.treatment?.toString().orEmpty())
                    put("transferred", row.transferred?.toString().orEmpty())
                    put("referral_facility", row.referral_facility?.toString().orEmpty())
                    put("advice_given", row.advice_given?.toString().orEmpty())
                    put("follow_up_date", row.follow_up_date?.toString().orEmpty())
                }
            }
        }
    }
}
