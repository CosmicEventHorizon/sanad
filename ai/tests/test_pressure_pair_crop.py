import sys,unittest
from pathlib import Path
import cv2,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pressure_pair_crop import split_pressure_pair

class PressurePairCropTests(unittest.TestCase):
 def test_clear_delimiter_separates_source_pixels(self):
  image=np.full((80,240,3),240,np.uint8)
  cv2.putText(image,'120',(8,57),cv2.FONT_HERSHEY_SIMPLEX,1.3,(150,40,20),2)
  cv2.line(image,(106,58),(124,20),(150,40,20),2)
  cv2.putText(image,'80',(139,57),cv2.FONT_HERSHEY_SIMPLEX,1.3,(150,40,20),2)
  pair=split_pressure_pair(image)
  self.assertIsNotNone(pair)
  self.assertEqual(2,len(pair))
  self.assertTrue(all(p.shape[0]==80 and p.shape[1]<image.shape[1] for p in pair))
 def test_unseparated_digits_do_not_manufacture_delimiter(self):
  for text in ['112171','120180','111111','18080','77','120','123456789']:
   image=np.full((80,380,3),240,np.uint8)
   cv2.putText(image,text,(8,57),cv2.FONT_HERSHEY_SIMPLEX,1.3,(150,40,20),2)
   self.assertIsNone(split_pressure_pair(image),text)
