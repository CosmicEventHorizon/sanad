import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import diagnose_android_pipeline as pipeline
from diagnose_android_pipeline import Detection
from sparse_label_geometry import estimate_sparse_labels,transform_box
from structure_geometry import locate_relative_outline,relative_box


class SparseGeometryTests(unittest.TestCase):
    def photo(self,box):
        a=1.4*math.cos(.18);b=1.4*math.sin(.18)
        return Detection(a*box.center_x-b*box.center_y+120,b*box.center_x+a*box.center_y-310,
                         box.width*1.4,box.height*1.4,.18,.95,box.class_id)

    def test_missing_label_is_recovered_from_two_visible_labels(self):
        refs={i:Detection(x,y,100,25,0,1,i) for i,(x,y) in enumerate([(200,200),(900,900),(500,1400)])}
        fit=estimate_sparse_labels(refs,{i:self.photo(box) for i,box in refs.items() if i!=2})
        restored=transform_box(self.photo(refs[2]),fit.inverse)
        self.assertAlmostEqual(restored.center_x,500,places=3);self.assertAlmostEqual(restored.center_y,1400,places=3)
        self.assertAlmostEqual(restored.width,100,places=3);self.assertLess(fit.confidence,.6)

    def test_wrong_label_is_excluded_by_consensus(self):
        refs={i:Detection(150+i%2*600,200+i//2*650,100,25,0,1,i) for i in range(6)}
        observed={i:self.photo(box) for i,box in refs.items()};observed[0]=Detection(2000,2100,140,35,.18,.99,0)
        fit=estimate_sparse_labels(refs,observed)
        self.assertEqual(fit.inlier_ids,set(range(1,6)))

    def test_one_label_has_low_confidence_and_no_labels_have_no_fit(self):
        ref=Detection(400,800,100,25,0,1,2)
        fit=estimate_sparse_labels({2:ref},{2:self.photo(ref)})
        self.assertEqual(fit.confidence,.2);self.assertIsNone(estimate_sparse_labels({2:ref},{}))

    def test_relative_outline_in_rotated_photo_and_unrelated_square(self):
        anchor=Detection(200,300,100,30,.2,.9,0);relative=[1.2,0,1.5,1]
        expected=relative_box(anchor,relative);observed=Detection(expected.center_x+3,expected.center_y,28,29,.2,.8,0)
        found=locate_relative_outline(anchor,relative,[observed],True)
        self.assertIsNotNone(found);self.assertLessEqual(found[1],.5)
        self.assertIsNone(locate_relative_outline(anchor,relative,[Detection(900,900,28,28,0,.99,0)],True))


class UnregisteredPipelineTests(unittest.TestCase):
    def run_pipeline(self,detected_label,handwriting=False):
        root=tempfile.TemporaryDirectory();self.addCleanup(root.cleanup);folder=Path(root.name)
        source=np.full((300,300,3),245,np.uint8)
        import cv2
        cv2.rectangle(source,(140,90),(160,110),(0,0,0),2)
        anchor_model,hand_model,outline_model=object(),object(),object();calls=[]
        outline=Detection(150,100,20,20,0,.9,0)
        def detector(image,model,config,count):
            calls.append(model)
            boxes=[outline] if model is outline_model else [Detection(100,100,80,20,0,.95,0)] if model is anchor_model and detected_label else []
            if model is hand_model and handwriting:boxes=[Detection(150,100,14,14,0,.99,0)]
            return boxes,np.zeros((32,32,3),np.uint8),(1,6,1)
        anchors=[dict(class_id=0,field_id='selected',field_type='boolean',relative_crop=[1,0,1.25,1],canonical_anchor=[.05,.05,.10,.06])]
        spec=dict(pipeline=dict(anchor_detection={},handwriting_detection={},structure_detection=dict(model='outlines.onnx',layout='unused.json'),
            checkbox_recognition=dict(minimum_ink_ratio=.08),handwriting_recognition=dict(model_directory='text'),numeric_recognition=dict(model_directory='numbers')))
        with patch.object(pipeline,'load_image',return_value=source),patch.object(pipeline,'run_detector',side_effect=detector),\
             patch.object(pipeline,'register_from_template',return_value=None),patch('sparse_label_geometry.estimate_sparse_labels',return_value=None),\
             patch('dayone_ocr.session',return_value=outline_model),patch.object(pipeline,'make_contact_sheet'):
            result=pipeline.process_form(folder/'test.png',folder,anchor_model,hand_model,anchors,spec,SimpleNamespace(assets=folder),source,
                SimpleNamespace(probability=lambda image:.1,threshold=.5))
        return result,calls,outline_model

    def test_outline_detector_runs_without_any_labels_or_registration(self):
        report,calls,model=self.run_pipeline(False)
        self.assertIn(model,calls);self.assertTrue(report['outline_detector_ran'])
        self.assertEqual(report['standardization_mode'],'deskew_only');self.assertEqual(report['observed_checkbox_count'],1)
        self.assertEqual(report['fields'][0]['value'],'')

    def test_unregistered_checkbox_uses_observed_outline_beside_a_label(self):
        report,calls,model=self.run_pipeline(True)
        self.assertIn(model,calls);field=report['fields'][0]
        self.assertEqual(field['localization'],'observed_relative_checkbox')
        self.assertLessEqual(field['confidence'],.5)

    def test_unassigned_square_cannot_erase_unassigned_handwriting_evidence(self):
        report,_,_=self.run_pipeline(False,handwriting=True)
        self.assertEqual(report['outline_detection_count'],1)
        self.assertEqual(report['handwriting_detection_count'],1)


if __name__=='__main__':unittest.main()
