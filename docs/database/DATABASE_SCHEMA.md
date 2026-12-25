## Patient

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `cin` | `TEXT` | Yes | - |
| `first_name` | `TEXT` | No | - |
| `last_name` | `TEXT` | No | - |
| `date_of_birth` | `DATE` | No | - |

## Record

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `patient_id` | `TEXT` | Yes | FK → Patient.id |
| `form_type` | `ENUM` | Yes | Values: RecordDetails, MotherHistory, Pregnancy, Delivery, MotherEarlyPP, NeonateEarlyPN, MotherLatePP, NeonateLatePN |
| `created_at` | `TIMESTAMP` | Yes | - |
| `review_status` | `BOOLEAN` | Yes | DEFAULT false |
| `record_images` | `TEXT[]` | No | - |
| `record_data` | `TEXT` | Yes | Raw recognition JSON. |

## RecordDetails

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `form_number` | `TEXT` | No | - |
| `region` | `TEXT` | No | - |
| `province` | `TEXT` | No | - |
| `health_facility_name` | `TEXT` | No | - |
| `health_facility_type` | `ENUM` | No | Values: dr, csc, csu, csca, csua, other. |
| `facility_mobility` | `ENUM` | No | Values: fixed, mobile. |
| `parturient_name` | `TEXT` | No | - |
| `high_risk_pregnancy` | `BOOLEAN` | No | - |
| `risk_factors_anemia` | `BOOLEAN` | No | - |
| `risk_factors_metrorrhagia` | `BOOLEAN` | No | - |
| `risk_factors_hypertension` | `BOOLEAN` | No | - |
| `risk_factors_infection` | `BOOLEAN` | No | - |
| `risk_factors_diabetes` | `BOOLEAN` | No | - |
| `risk_factors_preeclampsia` | `BOOLEAN` | No | - |
| `risk_factors_cardiopathy` | `BOOLEAN` | No | - |
| `risk_factors_eclampsia` | `BOOLEAN` | No | - |
| `risk_factors_other` | `TEXT` | No | - |

## MotherHistory

### MotherHistory

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `age_years` | `INTEGER` | No | - |
| `cin` | `TEXT` | Yes | - |
| `education_level` | `TEXT` | No | - |
| `occupation` | `TEXT` | No | - |
| `address` | `TEXT` | No | - |
| `phone` | `TEXT` | No | - |
| `spouse_name` | `TEXT` | No | - |
| `spouse_occupation` | `TEXT` | No | - |
| `consanguinity` | `BOOLEAN` | No | - |
| `desired_pregnancy` | `BOOLEAN` | No | - |
| `family_history_woman_family_hypertension` | `TEXT` | No | - |
| `family_history_spouse_family_hypertension` | `TEXT` | No | - |
| `family_history_woman_family_diabetes` | `TEXT` | No | - |
| `family_history_spouse_family_diabetes` | `TEXT` | No | - |
| `family_history_woman_family_hereditary_diseases` | `TEXT` | No | - |
| `family_history_spouse_family_hereditary_diseases` | `TEXT` | No | - |
| `family_history_woman_family_malformations` | `TEXT` | No | - |
| `family_history_spouse_family_malformations` | `TEXT` | No | - |
| `family_history_woman_family_allergies` | `TEXT` | No | - |
| `family_history_spouse_family_allergies` | `TEXT` | No | - |
| `woman_history_medical` | `TEXT` | No | - |
| `woman_history_surgical` | `TEXT` | No | - |
| `woman_history_gynecological` | `TEXT` | No | - |
| `gravidity` | `INTEGER` | No | - |
| `parity` | `INTEGER` | No | - |
| `living_children` | `INTEGER` | No | - |
| `tetanus_vaccination_dose_1` | `BOOLEAN` | No | - |
| `tetanus_vaccination_dose_2` | `BOOLEAN` | No | - |
| `tetanus_vaccination_dose_3` | `BOOLEAN` | No | - |
| `tetanus_vaccination_dose_4` | `BOOLEAN` | No | - |
| `tetanus_vaccination_dose_5` | `BOOLEAN` | No | - |
| `rubella_vaccinated` | `BOOLEAN` | No | - |
| `rubella_vaccination_date` | `DATE` | No | - |
| `hepatitis_b_vaccinated` | `BOOLEAN` | No | - |
| `hepatitis_b_vaccination_date` | `DATE` | No | - |
| `cervical_smear_or_via_result` | `TEXT` | No | - |

### MotherHistoryPregnancyAnomaly

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | FK → Record.id; FK → MotherHistory.record_id |
| `anomaly_type` | `ENUM` | Yes | UNIQUE(record_id, anomaly_type); Values: MISCARRIAGE, PRETERM_DELIVERY, INTRAUTERINE_FETAL_DEATH, OTHER. |
| `count` | `INTEGER` | No | - |
| `date` | `DATE` | No | - |
| `place` | `TEXT` | No | - |
| `gestational_age_weeks` | `REAL` | No | - |
| `other_description` | `TEXT` | No | - |

### MotherHistoryDelivery

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | FK → Record.id; FK → MotherHistory.record_id |
| `delivery_number` | `INTEGER` | Yes | UNIQUE(record_id, delivery_number); CHECK 1..5 |
| `date` | `DATE` | No | - |
| `delivery_method` | `TEXT` | No | - |
| `cesarean_indication` | `TEXT` | No | - |
| `maternal_complication` | `TEXT` | No | - |
| `newborn_weight_g` | `REAL` | No | - |
| `newborn_complication` | `TEXT` | No | - |

## Pregnancy

### Pregnancy

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `last_menstrual_period_date` | `DATE` | No | - |
| `height_cm` | `REAL` | No | - |
| `blood_group` | `ENUM` | No | Values: A, B, O, AB. |
| `rhesus_factor` | `ENUM` | No | Values: POSITIVE, NEGATIVE. |
| `expected_delivery_date` | `DATE` | No | - |
| `post_term_date` | `DATE` | No | - |

### PregnancyVisit

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | FK → Record.id; FK → Pregnancy.record_id |
| `visit_number` | `INTEGER` | Yes | UNIQUE(record_id, visit_number); CHECK 1..9 |
| `appointment_date` | `DATE` | No | - |
| `attendance_date` | `DATE` | No | - |
| `outreach_visits` | `TEXT` | No | - |
| `gestational_age_weeks` | `REAL` | No | - |
| `weight_kg` | `REAL` | No | - |
| `systolic_bp_mmhg` | `INTEGER` | No | - |
| `diastolic_bp_mmhg` | `INTEGER` | No | - |
| `skeletal_abnormalities` | `TEXT` | No | - |
| `conjunctiva_condition` | `TEXT` | No | - |
| `breast_exam` | `TEXT` | No | - |
| `edema` | `TEXT` | No | - |
| `active_fetal_movements` | `TEXT` | No | - |
| `fundal_height_cm` | `REAL` | No | - |
| `fetal_heart_rate_bpm` | `INTEGER` | No | - |
| `speculum_exam` | `TEXT` | No | - |
| `cervix_condition` | `TEXT` | No | - |
| `fetal_presentation` | `TEXT` | No | - |
| `pelvis_exam` | `TEXT` | No | - |
| `glycosuria` | `TEXT` | No | - |
| `albuminuria` | `TEXT` | No | - |
| `rubella_result` | `TEXT` | No | - |
| `toxoplasmosis_result` | `TEXT` | No | - |
| `syphilis_result` | `TEXT` | No | - |
| `hepatitis_b_surface_antigen_result` | `TEXT` | No | - |
| `hiv_result` | `TEXT` | No | - |
| `hemoglobin_g_dl` | `REAL` | No | - |
| `platelets_per_ul` | `INTEGER` | No | - |
| `blood_glucose_g_l` | `REAL` | No | - |
| `irregular_antibody_screen_result` | `TEXT` | No | - |
| `iron_given` | `TEXT` | No | - |
| `examiner_role` | `TEXT` | No | - |

## Delivery

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `patient_name` | `TEXT` | No | - |
| `delivery_setting` | `ENUM` | No | Values: SUPERVISED, HOME. |
| `facility_type` | `ENUM` | No | Values: BIRTH_CENTER, MATERNITY_UNIT, PRIVATE_CLINIC, OTHER. |
| `other_facility_type` | `TEXT` | No | - |
| `qualified_attendant_present` | `BOOLEAN` | No | - |
| `other_attendant` | `TEXT` | No | - |
| `delivery_date` | `DATE` | No | - |
| `delivery_mode` | `ENUM` | No | Values: NON_INSTRUMENTAL_VAGINAL, INSTRUMENTAL_VAGINAL, PLANNED_CESAREAN, EMERGENCY_CESAREAN. |
| `instruments_forceps` | `BOOLEAN` | No | - |
| `instruments_vacuum` | `BOOLEAN` | No | - |
| `episiotomy` | `BOOLEAN` | No | - |
| `cesarean_indication` | `TEXT` | No | - |
| `complications_present` | `BOOLEAN` | No | - |
| `complication_timing_during_delivery` | `BOOLEAN` | No | - |
| `complication_timing_postpartum` | `BOOLEAN` | No | - |
| `complication_types_preeclampsia` | `BOOLEAN` | No | - |
| `complication_types_eclampsia` | `BOOLEAN` | No | - |
| `complication_types_hemorrhage` | `BOOLEAN` | No | - |
| `complication_types_infection` | `BOOLEAN` | No | - |
| `complication_types_other` | `BOOLEAN` | No | - |
| `other_complication` | `TEXT` | No | - |
| `newborn_status` | `ENUM` | No | Values: ALIVE, STILLBORN, DIED_WITHIN_24_HOURS. |
| `newborn_sex` | `TEXT` | No | - |
| `birth_weight_g` | `REAL` | No | - |
| `head_circumference_cm` | `REAL` | No | - |
| `newborn_abnormality` | `TEXT` | No | - |
| `gestational_age_weeks` | `REAL` | No | - |

## MotherEarlyPP

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `visit_timing` | `ENUM` | No | Values: DAY_7_TO_8, AFTER_DAY_8. |
| `consultation_date` | `DATE` | No | - |
| `temperature_c` | `REAL` | No | - |
| `systolic_bp_mmhg` | `INTEGER` | No | - |
| `diastolic_bp_mmhg` | `INTEGER` | No | - |
| `pulse_bpm` | `INTEGER` | No | - |
| `weight_kg` | `REAL` | No | - |
| `conjunctiva_condition` | `ENUM` | No | Values: NORMAL, PALE. |
| `uterine_globe_present` | `BOOLEAN` | No | - |
| `lochia_odorless` | `BOOLEAN` | No | - |
| `lochia_foul_smelling` | `BOOLEAN` | No | - |
| `lochia_clear` | `BOOLEAN` | No | - |
| `lochia_bloody` | `BOOLEAN` | No | - |
| `lochia_yellowish` | `BOOLEAN` | No | - |
| `perineum_condition` | `ENUM` | No | Values: NORMAL, EPISIOTOMY, TEAR. |
| `perineum_repaired` | `BOOLEAN` | No | - |
| `sphincter_condition` | `ENUM` | No | Values: NORMAL, ABNORMAL. |
| `cesarean_performed` | `BOOLEAN` | No | - |
| `cesarean_scar_condition` | `TEXT` | No | - |
| `breast_conditions_normal` | `BOOLEAN` | No | - |
| `breast_conditions_lymphangitis` | `BOOLEAN` | No | - |
| `breast_conditions_mastitis_or_abscess` | `BOOLEAN` | No | - |
| `calf_findings_normal` | `BOOLEAN` | No | - |
| `calf_findings_red` | `BOOLEAN` | No | - |
| `calf_findings_warm` | `BOOLEAN` | No | - |
| `calf_findings_painful_dorsiflexion` | `BOOLEAN` | No | - |
| `complications_present` | `BOOLEAN` | No | - |
| `complications_hemorrhage` | `BOOLEAN` | No | - |
| `complications_breast_complication` | `BOOLEAN` | No | - |
| `complications_infection` | `BOOLEAN` | No | - |
| `complications_anemia` | `BOOLEAN` | No | - |
| `complications_eclampsia` | `BOOLEAN` | No | - |
| `complications_other` | `BOOLEAN` | No | - |
| `complications_phlebitis` | `BOOLEAN` | No | - |
| `medications_taken` | `BOOLEAN` | No | - |
| `iron_prescribed` | `BOOLEAN` | No | - |
| `vitamin_a_prescribed` | `BOOLEAN` | No | - |
| `other_treatment` | `TEXT` | No | - |
| `next_appointment_date` | `DATE` | No | - |
| `wants_family_planning` | `BOOLEAN` | No | - |
| `family_planning_method` | `ENUM` | No | Values: PILL, IUD, OTHER. |
| `other_family_planning_method` | `TEXT` | No | - |
| `contraception_prescribed` | `BOOLEAN` | No | - |
| `family_planning_referral` | `BOOLEAN` | No | - |
| `reason_declined_family_planning` | `TEXT` | No | - |

## NeonateEarlyPN

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `consultation_date` | `DATE` | No | - |
| `age_days` | `INTEGER` | No | - |
| `temperature_c` | `REAL` | No | - |
| `weight_g` | `REAL` | No | - |
| `length_cm` | `REAL` | No | - |
| `head_circumference_cm` | `REAL` | No | - |
| `premature` | `BOOLEAN` | No | - |
| `small_for_gestational_age` | `BOOLEAN` | No | - |
| `feeding_method` | `ENUM` | No | Values: EXCLUSIVE_BREASTFEEDING, FORMULA, MIXED. |
| `danger_signs_convulsions` | `BOOLEAN` | No | - |
| `danger_signs_refusal_to_feed` | `BOOLEAN` | No | - |
| `danger_signs_hematemesis` | `BOOLEAN` | No | - |
| `danger_signs_melena` | `BOOLEAN` | No | - |
| `danger_signs_diarrhea` | `BOOLEAN` | No | - |
| `danger_signs_jaundice` | `BOOLEAN` | No | - |
| `danger_signs_subcostal_retractions` | `BOOLEAN` | No | - |
| `danger_signs_cough` | `BOOLEAN` | No | - |
| `danger_signs_abnormal_respiratory_rate` | `BOOLEAN` | No | - |
| `danger_signs_fever` | `BOOLEAN` | No | - |
| `danger_signs_hypothermia` | `BOOLEAN` | No | - |
| `danger_signs_other` | `BOOLEAN` | No | - |
| `other_danger_sign` | `TEXT` | No | - |
| `trauma_or_malformations_caput_or_cephalohematoma` | `BOOLEAN` | No | - |
| `trauma_or_malformations_congenital_hip_dislocation` | `BOOLEAN` | No | - |
| `trauma_or_malformations_reduced_limb_mobility` | `BOOLEAN` | No | - |
| `trauma_or_malformations_other` | `BOOLEAN` | No | - |
| `other_trauma_or_malformation` | `TEXT` | No | - |
| `breastfeeding_evaluation` | `ENUM` | No | Values: NORMAL, PROBLEMS. |
| `vaccines_given_today_bcg` | `BOOLEAN` | No | - |
| `vaccines_given_today_hepatitis_b` | `BOOLEAN` | No | - |
| `vitamin_d_supplementation` | `BOOLEAN` | No | - |
| `complications_or_malformations_jaundice` | `BOOLEAN` | No | - |
| `complications_or_malformations_infection` | `BOOLEAN` | No | - |
| `complications_or_malformations_conjunctivitis` | `BOOLEAN` | No | - |
| `complications_or_malformations_trauma` | `BOOLEAN` | No | - |
| `complications_or_malformations_malformation` | `BOOLEAN` | No | - |
| `complications_or_malformations_other` | `BOOLEAN` | No | - |
| `examiner_role` | `TEXT` | No | - |
| `decision` | `TEXT` | No | - |
| `treatment` | `TEXT` | No | - |
| `transferred` | `BOOLEAN` | No | - |
| `referral_facility` | `TEXT` | No | - |
| `advice_given` | `BOOLEAN` | No | - |
| `follow_up_date` | `DATE` | No | - |

## MotherLatePP

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `visit_timing` | `ENUM` | No | Values: DAY_40_TO_50, AFTER_DAY_50. |
| `consultation_date` | `DATE` | No | - |
| `temperature_c` | `REAL` | No | - |
| `systolic_bp_mmhg` | `INTEGER` | No | - |
| `diastolic_bp_mmhg` | `INTEGER` | No | - |
| `pulse_bpm` | `INTEGER` | No | - |
| `weight_kg` | `REAL` | No | - |
| `conjunctiva_condition` | `ENUM` | No | Values: NORMAL, PALE. |
| `uterine_globe_present` | `BOOLEAN` | No | - |
| `lochia_odorless` | `BOOLEAN` | No | - |
| `lochia_foul_smelling` | `BOOLEAN` | No | - |
| `lochia_clear` | `BOOLEAN` | No | - |
| `lochia_bloody` | `BOOLEAN` | No | - |
| `lochia_yellowish` | `BOOLEAN` | No | - |
| `perineum_condition` | `ENUM` | No | Values: NORMAL, EPISIOTOMY, TEAR. |
| `perineum_repaired` | `BOOLEAN` | No | - |
| `sphincter_condition` | `ENUM` | No | Values: NORMAL, ABNORMAL. |
| `cesarean_performed` | `BOOLEAN` | No | - |
| `cesarean_scar_condition` | `TEXT` | No | - |
| `breast_conditions_normal` | `BOOLEAN` | No | - |
| `breast_conditions_lymphangitis` | `BOOLEAN` | No | - |
| `breast_conditions_mastitis_or_abscess` | `BOOLEAN` | No | - |
| `calf_findings_normal` | `BOOLEAN` | No | - |
| `calf_findings_red` | `BOOLEAN` | No | - |
| `calf_findings_warm` | `BOOLEAN` | No | - |
| `calf_findings_painful_dorsiflexion` | `BOOLEAN` | No | - |
| `complications_present` | `BOOLEAN` | No | - |
| `complications_hemorrhage` | `BOOLEAN` | No | - |
| `complications_breast_complication` | `BOOLEAN` | No | - |
| `complications_infection` | `BOOLEAN` | No | - |
| `complications_anemia` | `BOOLEAN` | No | - |
| `complications_eclampsia` | `BOOLEAN` | No | - |
| `complications_other` | `BOOLEAN` | No | - |
| `complications_phlebitis` | `BOOLEAN` | No | - |
| `medications_taken` | `BOOLEAN` | No | - |
| `iron_prescribed` | `BOOLEAN` | No | - |
| `vitamin_a_prescribed` | `BOOLEAN` | No | - |
| `other_treatment` | `TEXT` | No | - |
| `next_appointment_date` | `DATE` | No | - |
| `wants_family_planning` | `BOOLEAN` | No | - |
| `family_planning_method` | `ENUM` | No | Values: PILL, IUD, OTHER. |
| `other_family_planning_method` | `TEXT` | No | - |
| `contraception_prescribed` | `BOOLEAN` | No | - |
| `family_planning_referral` | `BOOLEAN` | No | - |
| `reason_declined_family_planning` | `TEXT` | No | - |

## NeonateLatePN

| Attribute | Type | NOT NULL | Notes |
|---|---|:---:|---|
| `id` | `TEXT` | Yes | PK |
| `record_id` | `TEXT` | Yes | UNIQUE; FK → Record.id |
| `consultation_date` | `DATE` | No | - |
| `age_days` | `INTEGER` | No | - |
| `temperature_c` | `REAL` | No | - |
| `weight_g` | `REAL` | No | - |
| `length_cm` | `REAL` | No | - |
| `head_circumference_cm` | `REAL` | No | - |
| `premature` | `BOOLEAN` | No | - |
| `small_for_gestational_age` | `BOOLEAN` | No | - |
| `feeding_method` | `ENUM` | No | Values: EXCLUSIVE_BREASTFEEDING, FORMULA, MIXED. |
| `danger_signs_convulsions` | `BOOLEAN` | No | - |
| `danger_signs_refusal_to_feed` | `BOOLEAN` | No | - |
| `danger_signs_hematemesis` | `BOOLEAN` | No | - |
| `danger_signs_melena` | `BOOLEAN` | No | - |
| `danger_signs_diarrhea` | `BOOLEAN` | No | - |
| `danger_signs_jaundice` | `BOOLEAN` | No | - |
| `danger_signs_subcostal_retractions` | `BOOLEAN` | No | - |
| `danger_signs_cough` | `BOOLEAN` | No | - |
| `danger_signs_abnormal_respiratory_rate` | `BOOLEAN` | No | - |
| `danger_signs_fever` | `BOOLEAN` | No | - |
| `danger_signs_hypothermia` | `BOOLEAN` | No | - |
| `danger_signs_other` | `BOOLEAN` | No | - |
| `other_danger_sign` | `TEXT` | No | - |
| `trauma_or_malformations_caput_or_cephalohematoma` | `BOOLEAN` | No | - |
| `trauma_or_malformations_congenital_hip_dislocation` | `BOOLEAN` | No | - |
| `trauma_or_malformations_reduced_limb_mobility` | `BOOLEAN` | No | - |
| `trauma_or_malformations_other` | `BOOLEAN` | No | - |
| `other_trauma_or_malformation` | `TEXT` | No | - |
| `breastfeeding_evaluation` | `ENUM` | No | Values: NORMAL, PROBLEMS. |
| `vaccines_given_today_bcg` | `BOOLEAN` | No | - |
| `vaccines_given_today_hepatitis_b` | `BOOLEAN` | No | - |
| `vitamin_d_supplementation` | `BOOLEAN` | No | - |
| `complications_or_malformations_jaundice` | `BOOLEAN` | No | - |
| `complications_or_malformations_infection` | `BOOLEAN` | No | - |
| `complications_or_malformations_conjunctivitis` | `BOOLEAN` | No | - |
| `complications_or_malformations_trauma` | `BOOLEAN` | No | - |
| `complications_or_malformations_malformation` | `BOOLEAN` | No | - |
| `complications_or_malformations_other` | `BOOLEAN` | No | - |
| `examiner_role` | `TEXT` | No | - |
| `decision` | `TEXT` | No | - |
| `treatment` | `TEXT` | No | - |
| `transferred` | `BOOLEAN` | No | - |
| `referral_facility` | `TEXT` | No | - |
| `advice_given` | `BOOLEAN` | No | - |
| `follow_up_date` | `DATE` | No | - |

## Storage

| Bucket | Public |
|---|:---:|
| `sanad-scans` | false |
