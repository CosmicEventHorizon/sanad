import sys
import unittest
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from checkbox_mark_evidence import evidence,refine_probability,has_visible_pixels


class CheckboxEvidenceTests(unittest.TestCase):
    def test_white_padding_is_not_observed_checkbox_paper(self):
        image=np.full((32,32,3),255,np.uint8)
        self.assertFalse(has_visible_pixels(image))
        cv2.rectangle(image,(3,3),(28,28),(25,25,25),2)
        self.assertTrue(has_visible_pixels(image))
    def test_observed_blue_pen_disagreement_is_checked_but_reviewable(self):
        image=np.full((32,32,3),235,np.uint8)
        cv2.rectangle(image,(3,3),(28,28),(25,25,25),2)
        cv2.line(image,(10,11),(21,22),(150,40,20),3)
        self.assertEqual(refine_probability(image,.12),.51)

    def test_small_disconnected_blobs_are_disagreement_not_confident_absence(self):
        image=np.full((32,32,3),235,np.uint8)
        cv2.rectangle(image,(3,3),(28,28),(25,25,25),2)
        for x,y in [(11,12),(17,18),(20,11)]:cv2.rectangle(image,(x,y),(x+1,y+1),(70,70,70),-1)
        self.assertFalse(evidence(image));self.assertEqual(refine_probability(image,.9),.49)

    def test_noise_and_paper_colour_do_not_create_a_tick(self):
        rng=np.random.default_rng(241225)
        for paper in [(210,190,240),(240,220,200),(225,225,225)]:
            for _ in range(10):
                image=np.clip(np.full((32,32,3),paper)+rng.normal(0,3,(32,32,3)),0,255).astype(np.uint8)
                cv2.rectangle(image,(3,3),(28,28),(25,25,25),2)
                self.assertFalse(evidence(image))

    def test_black_blue_filled_and_crossed_marks_survive(self):
        for ink in [(15,15,15),(150,40,20)]:
            for filled in [False,True]:
                image=np.full((32,32,3),(205,185,240),np.uint8)
                cv2.rectangle(image,(3,3),(28,28),(25,25,25),2)
                if filled:cv2.rectangle(image,(5,5),(26,26),ink,-1)
                else:
                    cv2.line(image,(6,7),(24,25),ink,2);cv2.line(image,(24,7),(6,25),ink,2)
                self.assertTrue(evidence(image))


if __name__=='__main__':unittest.main()
