import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from prepare_pregnancy_label_training import warped_labels

class PregnancyLabelAugmentationTests(unittest.TestCase):
    def test_box_follows_camera_transform(self):
        points=np.float32([[10,20],[30,20],[30,30],[10,30]])
        matrix=np.float64([[2,0,5],[0,2,10],[0,0,1]])
        rows=warped_labels([(12,points)],matrix,100,100)
        self.assertEqual(12,rows[0][0]);box=rows[0][1]
        np.testing.assert_allclose(box.min(0),[.25,.50],atol=1e-6)
        np.testing.assert_allclose(box.max(0),[.65,.70],atol=1e-6)
    def test_partly_visible_heading_still_has_an_annotation(self):
        points=np.float32([[-5,5],[15,5],[15,15],[-5,15]])
        rows=warped_labels([(10,points)],np.eye(3),100,100)
        self.assertEqual(1,len(rows));self.assertGreaterEqual(rows[0][1].min(),0)
        self.assertLessEqual(rows[0][1].max(),1)
    def test_heading_outside_photo_is_not_fabricated(self):
        points=np.float32([[-35,5],[-15,5],[-15,15],[-35,15]])
        self.assertEqual([],warped_labels([(10,points)],np.eye(3),100,100))

if __name__=='__main__':unittest.main()
