import sys
import unittest
import json
import math
from types import SimpleNamespace
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from diagnose_android_pipeline import Detection,match_handwriting,run_detector


class HandwritingFragmentTest(unittest.TestCase):
    def test_label_entirely_beside_a_blank_field_is_not_assigned(self):
        label=Detection(-12,50,10,18,0,.9,0)
        matches,_=match_handwriting({0:self.anchor},self.fields,[label])
        self.assertNotIn('name',matches)

    def test_word_straddling_field_boundary_remains_eligible(self):
        word=Detection(-2,50,12,18,0,.9,0)
        matches,_=match_handwriting({0:self.anchor},self.fields,[word])
        self.assertIn('name',matches)

    def test_rotated_neighbor_digits_are_not_suppressed_as_duplicates(self):
        output=np.float32([[40,50],[50,50],[30,30],[5,5],[.9,.8],[math.pi/2,math.pi/2]])
        session=SimpleNamespace(get_inputs=lambda:[SimpleNamespace(name='image')],run=lambda *args:[output[None]])
        config={'input':{'width':128},'confidence_threshold':.25,'iou_threshold':.45}
        boxes,_,_=run_detector(np.zeros((128,128,3),np.uint8),session,config,1)
        self.assertEqual(len(boxes),2)

    def test_tall_word_reads_along_the_printed_field_axis(self):
        box=Detection(150,50,30,8,math.pi/2,.9,0)
        matches,_=match_handwriting({0:self.anchor},self.fields,[box])
        self.assertAlmostEqual(matches['name'].width,8)
        self.assertAlmostEqual(matches['name'].height,30)
        self.assertAlmostEqual(matches['name'].angle,0)

    def setUp(self):
        self.anchor=Detection(50,50,100,20,0,1,0)
        self.fields=[{'class_id':0,'field_id':'name','field_type':'text','relative_crop':[0,0,3,1]}]

    def test_separate_words_become_one_complete_line_crop(self):
        left=Detection(100,50,70,18,0,.8,0)
        right=Detection(200,50,80,20,0,.9,0)
        matches,_=match_handwriting({0:self.anchor},self.fields,[left,right])
        box=matches['name']
        self.assertAlmostEqual(box.center_x-box.width/2,65)
        self.assertAlmostEqual(box.center_x+box.width/2,240)
        json.dumps(box.__dict__)

    def test_printed_border_and_label_outside_field_do_not_join(self):
        word=Detection(160,50,80,20,0,.9,0)
        label=Detection(-20,50,30,18,0,.8,0)
        rule=Detection(150,59,280,2,0,.8,0)
        matches,_=match_handwriting({0:self.anchor},self.fields,[word,label,rule])
        self.assertEqual(matches['name'],word)

    def test_word_assigned_to_another_field_stays_separate(self):
        other={'class_id':0,'field_id':'other','field_type':'text','relative_crop':[3,0,5,1]}
        first=Detection(200,50,80,20,0,.9,0)
        second=Detection(330,50,40,20,0,.9,0)
        matches,_=match_handwriting({0:self.anchor},self.fields+[other],[first,second])
        self.assertEqual(matches['name'],first)
        self.assertEqual(matches['other'],second)

    def test_extra_word_does_not_fill_an_empty_neighboring_field(self):
        other={'class_id':0,'field_id':'province','field_type':'text','relative_crop':[3.5,0,7,1]}
        first=Detection(400,50,40,20,0,.9,0)
        second=Detection(520,50,60,20,0,.9,0)
        matches,_=match_handwriting({0:self.anchor},self.fields+[other],[first,second])
        self.assertNotIn('name',matches)
        self.assertAlmostEqual(matches['province'].center_x-matches['province'].width/2,380)
        self.assertAlmostEqual(matches['province'].center_x+matches['province'].width/2,550)


if __name__=='__main__':unittest.main()
