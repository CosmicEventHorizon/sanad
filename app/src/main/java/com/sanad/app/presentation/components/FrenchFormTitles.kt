package com.sanad.app.presentation.components

/** Printed headings from forms/01–08 PDFs. Intentionally independent of UI locale.
 * Canonical table/form identifiers remain internal to storage, routing and model assets.
 */
object FrenchFormTitles {
    fun folder(formType:String):String=when(formType) {
        "RecordDetails"->"Identification du dossier"
        "MotherHistory"->"Antécédents maternels"
        "Pregnancy"->"Grossesse actuelle"
        "Delivery"->"Accouchement"
        "MotherEarlyPP"->"Post-partum précoce — mère"
        "NeonateEarlyPN"->"Suivi néonatal précoce"
        "MotherLatePP"->"Post-partum tardif — mère"
        "NeonateLatePN"->"Suivi néonatal tardif"
        else->forForm(formType)
    }
    fun forForm(formType: String): String = when(formType) {
        "RecordDetails" -> "FICHE DE SURVEILLANCE DE LA GROSSESSE ET DU POST-PARTUM"
        "MotherHistory" -> "IDENTIFICATION ET ANTÉCÉDENTS"
        "Pregnancy" -> "GROSSESSE ACTUELLE"
        "Delivery" -> "DÉROULEMENT DE L'ACCOUCHEMENT"
        "MotherEarlyPP" -> "CONSULTATION DU POST-PARTUM PRÉCOCE — MÈRE"
        "NeonateEarlyPN" -> "CONSULTATION DU POST-PARTUM PRÉCOCE — NOUVEAU-NÉ"
        "MotherLatePP" -> "CONSULTATION DU POST-PARTUM TARDIF — MÈRE"
        "NeonateLatePN" -> "CONSULTATION DU POST-PARTUM TARDIF — NOUVEAU-NÉ"
        else -> "FORMULAIRE"
    }
}
