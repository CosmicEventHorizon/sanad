import json
from pathlib import Path
import sys
import unittest
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'ai/scripts'))
from form_title_evidence import match_title, fuse, title_lines,line_witnesses


class FormTitleEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config=json.loads((ROOT/'app/src/main/assets/models/form_title_fusion.json').read_text())
        cls.forms=['RecordDetails','MotherHistory','Pregnancy','Delivery','MotherEarlyPP','NeonateEarlyPN','MotherLatePP','NeonateLatePN']

    def prior(self,best):return {f:.999 if f==best else .001/7 for f in self.forms}
    def witness(self,text,detector=.96,ocr=.98):return dict(text=text,detector_confidence=detector,ocr_confidence=ocr)

    def test_printed_title_corrects_wrong_classifier_but_requires_review(self):
        result=fuse(self.prior('Delivery'),[self.witness('IDENTIFICATION ET ANTÉCÉDENTS')],self.config)
        self.assertEqual(result['form'],'MotherHistory')
        self.assertEqual(result['reason'],'title_corrected_classifier')
        self.assertTrue(result['needs_review'])

    def test_postpartum_title_without_role_is_not_assumed_to_be_mother(self):
        match=match_title('CONSULTATION DU POST-PARTUM PRÉCOCE',self.config)
        self.assertEqual(set(match['supported_forms']),{'MotherEarlyPP','NeonateEarlyPN'})
        self.assertEqual(fuse(self.prior('NeonateEarlyPN'),[self.witness('CONSULTATION DU POST-PARTUM PRÉCOCE')],self.config)['form'],'NeonateEarlyPN')
        self.assertTrue(fuse(self.prior('NeonateEarlyPN'),[self.witness('CONSULTATION DU POST-PARTUM PRÉCOCE')],self.config)['needs_review'])

    def test_early_late_and_mother_neonate_are_independent(self):
        match=match_title('CONSULTATION DU POST-PARTUM TARDIF\nNOUVEAU-NÉ',self.config)
        self.assertEqual(match['supported_forms'],['NeonateLatePN'])
        self.assertEqual(fuse(self.prior('NeonateEarlyPN'),[self.witness('CONSULTATION DU POST-PARTUM TARDIF NOUVEAU-NÉ')],self.config)['form'],'NeonateLatePN')
        match=match_title('CONSULTATION DU POSTPARTUM',self.config)
        self.assertEqual(len(match['supported_forms']),4)

    def test_body_labels_and_unreadable_titles_are_not_evidence(self):
        for text in ('GROSSESSE','ANTÉCÉDENTS PERSONNELS','Date de consultation','DÉROULEMENT DES ACCOUCHEMENTS ANTÉRIEURS','110/70',''):
            self.assertIsNone(match_title(text,self.config))
        for witnesses in ([],[self.witness('GROSSESSE ACTUELLE',ocr=.2)],[self.witness('GROSSESSE ACTUELLE',detector=.2)]):
            result=fuse(self.prior('MotherHistory'),witnesses,self.config)
            self.assertEqual(result['form'],'MotherHistory')
            self.assertTrue(result['needs_review'])

    def test_conflicting_titles_are_reviewable_classifier_fallback(self):
        result=fuse(self.prior('MotherHistory'),[self.witness('GROSSESSE ACTUELLE'),self.witness("DÉROULEMENT DE L'ACCOUCHEMENT")],self.config)
        self.assertEqual(result['form'],'MotherHistory')
        self.assertEqual(result['reason'],'conflicting_titles')
        self.assertTrue(result['needs_review'])

    def test_accents_and_small_ocr_errors(self):
        self.assertEqual(match_title('IDENTIFICATI0N ET ANTECEDENTS',self.config)['supported_forms'],['MotherHistory'])
        self.assertEqual(match_title("DÉROULEMENT DE L’ACCOUCHEMENT",self.config)['supported_forms'],['Delivery'])

    def test_duplicate_reads_are_not_extra_votes(self):
        witness=self.witness('GROSSESSE ACTUELLE')
        self.assertEqual(fuse(self.prior('Delivery'),[witness],self.config)['scores'],
                         fuse(self.prior('Delivery'),[witness,witness],self.config)['scores'])

    def test_compatible_subtitle_adds_role(self):
        result=fuse(self.prior('MotherEarlyPP'),[self.witness('CONSULTATION DU POST-PARTUM PRÉCOCE'),
            self.witness('CONSULTATION DU POST-PARTUM PRÉCOCE NOUVEAU-NÉ',ocr=.85)],self.config)
        self.assertEqual(result['effective_supported_forms'],['NeonateEarlyPN'])
        self.assertEqual(result['form'],'NeonateEarlyPN')
        self.assertTrue(result['needs_review'])

    def test_weak_relative_classifier_evidence_survives_smoothing(self):
        prior={f:.00001 for f in self.forms}
        prior.update(MotherLatePP=.996,MotherEarlyPP=.001,NeonateEarlyPN=.002)
        result=fuse(prior,[self.witness('CONSULTATION DU POST-PARTUM PRÉCOCE')],self.config)
        self.assertEqual(result['form'],'NeonateEarlyPN')
        self.assertTrue(result['needs_review'])

    def test_noisy_caption_does_not_veto_readable_main_heading(self):
        witnesses=line_witnesses([('IDENTIFICATION ET ANTÉCÉDENTS',.99),('garbled caption',.2)],.96)
        result=fuse(self.prior('Delivery'),witnesses,self.config)
        self.assertEqual(result['form'],'MotherHistory')

    def test_local_contrast_keeps_two_lines_tight_under_paper_shadow(self):
        height,width=90,400
        yy,xx=np.mgrid[:height,:width]
        image=np.repeat((60+xx*.2+yy*.6).astype(np.uint8)[...,None],3,axis=2)
        image[20:29,20:371]=12;image[56:64,20:131]=12
        lines=title_lines(image)
        self.assertEqual(len(lines),2)
        self.assertTrue(all(line.shape[0]<25 for line in lines))
        blank=np.full((50,120,3),60,np.uint8)
        self.assertIs(title_lines(blank)[0],blank)

    def test_weak_disagreeing_title_is_not_reported_as_agreement(self):
        result=fuse(self.prior('Delivery'),[self.witness('GROSSESSE ACTUELLE',detector=.36,ocr=.61)],self.config)
        self.assertEqual(result['form'],'Delivery')
        self.assertEqual(result['reason'],'unresolved_title_disagreement')
        self.assertTrue(result['needs_review'])

    def test_thin_page_edge_does_not_join_main_title_and_short_subtitle(self):
        image=np.full((80,440,3),220,np.uint8)
        image[:,0:5]=15
        image[12:27,20:421]=15
        image[51:61,150:261]=15
        lines=title_lines(image)
        self.assertEqual(len(lines),2)
        self.assertTrue(all(line.shape[0]<30 for line in lines))
        self.assertEqual(sum(np.any(line==15,axis=2).sum() for line in lines),
                         401*15+111*10+5*sum(line.shape[0] for line in lines))

    def test_nonfinite_title_confidence_is_not_evidence(self):
        result=fuse(self.prior('Delivery'),[self.witness('GROSSESSE ACTUELLE',ocr=float('nan'))],self.config)
        self.assertEqual(result['form'],'Delivery')
        self.assertTrue(result['needs_review'])

    def test_oversized_title_candidate_is_resampled_with_bounded_memory(self):
        from form_title_classifier import rectify_title
        from diagnose_android_pipeline import Detection
        image=np.full((1000,1000,3),220,np.uint8)
        crop=rectify_title(image,Detection(500,500,10000,4000,0,.9))
        self.assertLessEqual(max(crop.shape[:2]),2048)
        self.assertLessEqual(crop.shape[0]*crop.shape[1],512000)


if __name__=='__main__':unittest.main()
