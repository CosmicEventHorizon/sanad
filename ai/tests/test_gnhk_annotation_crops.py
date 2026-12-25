import sys,unittest
from pathlib import Path
import cv2,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gnhk_annotation_crops import rectify_annotation
class AnnotationCropTests(unittest.TestCase):
 def test_only_annotated_region_remains(self):
  image=np.full((100,200,3),255,np.uint8);cv2.rectangle(image,(2,2),(20,20),(255,0,0),-1);cv2.rectangle(image,(61,31),(99,59),(0,0,255),-1)
  crop,matrix=rectify_annotation(image,[[50,25],[150,25],[150,75],[50,75]])
  self.assertFalse(np.any((crop[:,:,0]>200)&(crop[:,:,2]<50)))
  self.assertTrue(np.any((crop[:,:,2]>200)&(crop[:,:,0]<50)))
 def test_invalid_polygon_is_rejected(self):
  with self.assertRaises(ValueError):rectify_annotation(np.zeros((20,20,3),np.uint8),[[1,1],[1,1],[1,1],[1,1]])
