import sys,unittest
from pathlib import Path
import cv2,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from ink_presence import has_ink

class InkPresenceTests(unittest.TestCase):
    def test_empty_paper_and_dotted_bottom_rule(self):
        for value in [180,235,255]:
            image=np.full((56,182,3),value,np.uint8)
            self.assertFalse(has_ink(image))
            for x in range(3,178,6):cv2.line(image,(x,49),(x+1,49),(100,100,100),1)
            self.assertFalse(has_ink(image))

    def test_faint_and_neutral_words_remain_visible(self):
        for color in [(140,140,140),(170,130,120),(30,30,30)]:
            image=np.full((60,240,3),205,np.uint8)
            cv2.putText(image,'writing',(5,40),cv2.FONT_HERSHEY_SIMPLEX,1,color,2)
            self.assertTrue(has_ink(image))

    def test_small_writing_in_a_tall_multiline_crop(self):
        image=np.full((160,270,3),155,np.uint8)
        cv2.putText(image,'small handwriting',(15,118),cv2.FONT_HERSHEY_SIMPLEX,.5,(105,105,105),1)
        self.assertTrue(has_ink(image))

    def test_lone_dash_is_preserved(self):
        for color in [(30,30,30),(170,130,120)]:
            image=np.full((40,80,3),235,np.uint8)
            cv2.line(image,(25,20),(55,20),color,2)
            self.assertTrue(has_ink(image))

    def test_shaded_cells_with_bright_borders(self):
        rng=np.random.default_rng(192)
        for level in [105,135]:
            image=np.clip(level+rng.normal(0,5,(64,160,1)),0,255).astype(np.uint8).repeat(3,axis=2)
            cv2.rectangle(image,(0,0),(159,63),(240,240,240),5)
            self.assertFalse(has_ink(image))
            cv2.putText(image,'word',(12,44),cv2.FONT_HERSHEY_SIMPLEX,.8,(25,25,25),2)
            self.assertTrue(has_ink(image))
