package com.sanad.app.infrastructure.ocr

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class FormTitleEvidenceTest {
    private val config=JSONObject(File("src/main/assets/models/form_title_fusion.json").readText())
    private val evidence=FormTitleEvidence(config)
    private val forms=listOf("RecordDetails","MotherHistory","Pregnancy","Delivery","MotherEarlyPP","NeonateEarlyPN","MotherLatePP","NeonateLatePN")
    private fun prior(best:String)=forms.associateWith { if(it==best).999f else .001f/7 }
    private fun witness(text:String,detector:Float=.96f,ocr:Float=.98f)=TitleWitness(text,detector,ocr)

    @Test fun fullPrintedHeadingCanCorrectAnOverconfidentWrongClassifier() {
        val decision=evidence.fuse(prior("Delivery"),listOf(witness("IDENTIFICATION ET ANTÉCÉDENTS")))
        assertEquals("MotherHistory",decision.form)
        assertEquals("title_corrected_classifier",decision.reason)
        assertTrue(decision.needsReview)
    }
    @Test fun missingRoleCannotBeInterpretedAsMother() {
        val match=checkNotNull(evidence.match("CONSULTATION DU POST-PARTUM PRÉCOCE"))
        assertEquals(setOf("MotherEarlyPP","NeonateEarlyPN"),match.supportedForms)
        val decision=evidence.fuse(prior("NeonateEarlyPN"),listOf(witness("CONSULTATION DU POST-PARTUM PRÉCOCE")))
        assertEquals("NeonateEarlyPN",decision.form)
        assertTrue(decision.needsReview)
    }
    @Test fun newbornSubtitleAndLatePhaseIdentifyLateNeonate() {
        val text="CONSULTATION DU POST-PARTUM TARDIF\nNOUVEAU-NÉ"
        assertEquals(setOf("NeonateLatePN"),evidence.match(text)?.supportedForms)
        assertEquals("NeonateLatePN",evidence.fuse(prior("NeonateEarlyPN"),listOf(witness(text))).form)
    }
    @Test fun partialPostpartumHeadingKeepsItsUnknownPhaseAndRole() {
        assertEquals(setOf("MotherEarlyPP","NeonateEarlyPN","MotherLatePP","NeonateLatePN"),
            evidence.match("CONSULTATION DU POSTPARTUM")?.supportedForms)
    }
    @Test fun accentsSpacingAndSmallOcrErrorsAreAccepted() {
        assertEquals(setOf("MotherHistory"),evidence.match("IDENTIFICATI0N ET ANTECEDENTS")?.supportedForms)
        assertEquals(setOf("Delivery"),evidence.match("DÉROULEMENT DE L’ACCOUCHEMENT")?.supportedForms)
    }
    @Test fun genericBodyWordsCannotIdentifyAForm() {
        for(text in listOf("GROSSESSE", "ANTÉCÉDENTS PERSONNELS", "Date de consultation", "DÉROULEMENT DES ACCOUCHEMENTS ANTÉRIEURS", "110/70", ""))
            assertNull(text,evidence.match(text))
    }
    @Test fun missingOrLowConfidenceTitlePreservesClassifierAndRequiresReview() {
        for(witnesses in listOf(emptyList(),listOf(witness("GROSSESSE ACTUELLE",ocr=.2f)),
            listOf(witness("GROSSESSE ACTUELLE",detector=.2f)))) {
            val decision=evidence.fuse(prior("MotherHistory"),witnesses)
            assertEquals("MotherHistory",decision.form)
            assertEquals("classifier_only",decision.reason)
            assertTrue(decision.needsReview)
        }
    }
    @Test fun conflictingHeadingsNeverSilentlyOverrideTheClassifier() {
        val decision=evidence.fuse(prior("MotherHistory"),listOf(witness("GROSSESSE ACTUELLE"),
            witness("DÉROULEMENT DE L'ACCOUCHEMENT")))
        assertEquals("MotherHistory",decision.form)
        assertEquals("conflicting_titles",decision.reason)
        assertTrue(decision.needsReview)
        val phases=evidence.fuse(prior("NeonateLatePN"),listOf(witness("CONSULTATION DU POST-PARTUM PRÉCOCE TARDIF NOUVEAU-NÉ")))
        assertEquals("conflicting_titles",phases.reason)
    }
    @Test fun repeatedReadingOfOneTitleDoesNotMultiplyItsVotes() {
        val text=witness("GROSSESSE ACTUELLE")
        val once=evidence.fuse(prior("Delivery"),listOf(text))
        val twice=evidence.fuse(prior("Delivery"),listOf(text,text))
        assertEquals(once.scores,twice.scores)
    }
    @Test fun compatibleSubtitleAddsRoleWithoutMultiplyingRepeatedEvidence() {
        val decision=evidence.fuse(prior("MotherEarlyPP"),listOf(witness("CONSULTATION DU POST-PARTUM PRÉCOCE"),
            witness("CONSULTATION DU POST-PARTUM PRÉCOCE NOUVEAU-NÉ",ocr=.85f)))
        assertEquals(setOf("NeonateEarlyPN"),decision.effectiveSupportedForms)
        assertEquals("NeonateEarlyPN",decision.form)
        assertTrue(decision.needsReview)
    }
    @Test fun weakRelativeClassifierEvidenceIsPreservedInsideAPartialHeading() {
        val probabilities=forms.associateWith { .00001f }.toMutableMap().apply {
            put("MotherLatePP",.996f);put("MotherEarlyPP",.001f);put("NeonateEarlyPN",.002f)
        }
        val decision=evidence.fuse(probabilities,listOf(witness("CONSULTATION DU POST-PARTUM PRÉCOCE")))
        assertEquals("NeonateEarlyPN",decision.form)
        assertTrue(decision.needsReview)
    }
    @Test fun aWeakDisagreeingTitleIsNotReportedAsAgreement() {
        val decision=evidence.fuse(prior("Delivery"),listOf(witness("GROSSESSE ACTUELLE",detector=.36f,ocr=.61f)))
        assertEquals("Delivery",decision.form)
        assertEquals("unresolved_title_disagreement",decision.reason)
        assertTrue(decision.needsReview)
    }
}
