import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from prepare_real_handwriting_curriculum import word_crop
from robust_crop_processing import straighten_crop


class CropGeometryRegressionTest(unittest.TestCase):
    def test_long_slanted_line_keeps_its_horizontal_reading_axis(self):
        image=np.full((500,1100,3),255,np.uint8)
        cv2.putText(image,'this theories are used to',(110,138),cv2.FONT_HERSHEY_SIMPLEX,1,(0,0,0),2)
        polygon=np.float32([[100,100],[900,100],[900,150],[100,150]])
        rotation=cv2.getRotationMatrix2D((500,250),-13,1.)
        image=cv2.warpAffine(image,rotation,(1100,500),borderValue=(255,255,255))
        polygon=cv2.transform(polygon[None],rotation)[0]
        expected=word_crop(image,polygon)
        self.assertGreater(expected.shape[1]/expected.shape[0],8)
        for winding in [polygon,polygon[::-1]]:
            for start in range(4):
                np.testing.assert_array_equal(word_crop(image,np.roll(winding,start,axis=0)),expected)

    def test_annotation_isolation_removes_neighboring_ink_without_cutting_word(self):
        image=np.full((100,160,3),255,np.uint8)
        image[45:65,30:80]=0
        image[20:35,90:105]=0
        region=[[20,10],[120,10],[120,80],[20,80]]
        word=[[30,45],[80,45],[80,65],[30,65]]
        original=word_crop(image,region)
        isolated=word_crop(image,region,mask_polygons=[word])
        self.assertEqual(np.count_nonzero(original[:,:,0]<32),1225)
        self.assertEqual(np.count_nonzero(isolated[:,:,0]<32),1000)

    def test_annotation_winding_and_start_corner_do_not_rotate_words(self):
        source=np.full((160,400,3),255,np.uint8)
        cv2.putText(source,'item',(80,95),cv2.FONT_HERSHEY_SCRIPT_SIMPLEX,2,(80,80,80),2)
        polygon=np.float32([[60,45],[300,40],[310,115],[55,120]])
        expected=word_crop(source,polygon)
        for winding in [polygon,polygon[::-1]]:
            for start in range(4):
                np.testing.assert_array_equal(word_crop(source,np.roll(winding,start,axis=0)),expected)

    def test_blue_rule_cannot_crop_away_faint_neutral_handwriting(self):
        source=np.full((100,400,3),255,np.uint8)
        cv2.line(source,(0,12),(399,12),(230,155,130),2)
        cv2.putText(source,'miracles',(25,74),cv2.FONT_HERSHEY_SCRIPT_SIMPLEX,1.7,(170,170,170),2)
        result=straighten_crop(source)
        def neutral_ink(image):
            image=image.astype(np.int16)
            return np.count_nonzero((np.ptp(image,axis=2)<3)&(image[:,:,0]<200))
        self.assertGreaterEqual(neutral_ink(result),neutral_ink(source)*.95)
        self.assertGreaterEqual(result.shape[0],45)

    def test_protected_mode_keeps_writing_when_color_mask_selects_a_distractor(self):
        source=np.full((100,400,3),255,np.uint8)
        cv2.rectangle(source,(120,5),(249,22),(150,30,20),-1)
        cv2.putText(source,'actual writing',(20,76),cv2.FONT_HERSHEY_SCRIPT_SIMPLEX,1.5,(190,190,190),2)
        result,matrix=straighten_crop(source,return_transform=True,protect_center=.8)
        central=np.float32([[[0,10],[400,10],[400,90],[0,90]]])
        points=cv2.perspectiveTransform(central,matrix)[0]
        self.assertGreaterEqual(points[:,1].min(),-1e-4)
        self.assertLessEqual(points[:,1].max(),result.shape[0]+1e-4)
        self.assertGreaterEqual(result.shape[0],80)


if __name__=='__main__': unittest.main()
