import sys,unittest
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from document_standardization import detect_page_quad, preserving_canvas, register_from_template, transform_points
from unittest.mock import patch
from diagnose_android_pipeline import canonical_anchor_geometry, Detection

class PageBoundaryTests(unittest.TestCase):
    def test_inner_table_is_not_the_page(self):
        image=np.full((1000,750,3),(220,210,240),np.uint8)
        cv2.rectangle(image,(70,220),(680,950),(30,30,30),3)
        for y in range(260,950,40):cv2.line(image,(70,y),(680,y),(30,30,30),2)
        cv2.putText(image,'HEADER',(90,130),cv2.FONT_HERSHEY_SIMPLEX,1,(20,20,20),2)
        self.assertIsNone(detect_page_quad(image))

    def test_outer_paper_on_desk_can_be_cropped(self):
        image=np.full((1200,900,3),70,np.uint8)
        cv2.rectangle(image,(80,70),(820,1130),(225,215,240),-1)
        self.assertIsNotNone(detect_page_quad(image))

    def test_warp_retains_source_corners_and_returns_canonical_translation(self):
        h=np.float64([[.70,-.04,35],[-.05,.68,-12],[-.00005,-.000065,1]])
        fitted=preserving_canvas(h,2172,2896)
        self.assertIsNotNone(fitted)
        matrix,size,offset=fitted
        corners=np.float32([[0,0],[2171,0],[2171,2895],[0,2895]])
        moved=transform_points(corners,matrix)
        self.assertTrue(np.all(moved>=0))
        self.assertTrue(np.all(moved[:,0]<=size[0]-1))
        self.assertTrue(np.all(moved[:,1]<=size[1]-1))
        self.assertGreater(size[1],2339)
        np.testing.assert_allclose(transform_points(corners,matrix),transform_points(corners,h)+offset,atol=.001)

    def test_footer_pixels_survive_registration_not_only_the_corners(self):
        image=np.full((1000,700,3),240,np.uint8)
        cv2.rectangle(image,(40,940),(660,980),(30,30,30),-1)
        h=np.float64([[1.5,0,0],[0,2.6,0],[0,0,1]])
        raw=(np.zeros((2339,1654,3),np.uint8),'template_homography',80,h)
        with patch('document_standardization._register_template_canonical',return_value=raw):
            result=register_from_template(image,image,return_matrix=True,return_geometry=True)
        output,_,_,matrix,_=result
        footer=transform_points(np.float32([[350,960]]),matrix)[0].astype(int)
        self.assertGreater(footer[1],2338)
        self.assertLess(output[footer[1],footer[0]].mean(),180)

    def test_identity_zoom_and_unsafe_transforms(self):
        identity=np.eye(3)
        _,size,offset=preserving_canvas(identity,1654,2339)
        self.assertEqual((1654,2339),size);self.assertEqual((0,0),offset)
        # A zoomed photograph can occupy only part of the canonical form.
        _,size,_=preserving_canvas(np.float64([[.5,0,300],[0,.5,500],[0,0,1]]),1200,1600)
        self.assertEqual((1654,2339),size)
        self.assertIsNone(preserving_canvas(np.float64([[1,0,0],[0,1,0],[.01,0,-1]]),1000,1500))
        self.assertIsNone(preserving_canvas(np.diag([50.,50.,1.]),1000,1500))

    def test_expanding_canvas_moves_field_geometry_without_changing_crop_scale(self):
        anchors=[dict(class_id=0,canonical_anchor=[.1,.2,.3,.25])]
        old=canonical_anchor_geometry({0:Detection(330.8,526.275,330.8,116.95,0,.9,0)},anchors)[0]
        moved=canonical_anchor_geometry({0:Detection(442.8,657.275,330.8,116.95,0,.9,0)},anchors,offset=(112,131))[0]
        self.assertAlmostEqual(old.center_x+112,moved.center_x,places=3)
        self.assertAlmostEqual(old.center_y+131,moved.center_y,places=3)
        self.assertEqual(old.width,moved.width);self.assertEqual(old.height,moved.height)

if __name__=='__main__':unittest.main()
