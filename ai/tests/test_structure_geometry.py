import sys,unittest
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from structure_geometry import StructureGeometry,box_from_points,colored_handwriting,is_checkbox_mark
from diagnose_android_pipeline import Detection

class StructureGeometryTests(unittest.TestCase):
    def test_confident_line_witness_excludes_an_adjacent_descender(self):
        source=np.full((150,300,3),235,np.uint8)
        cv2.putText(source,'g',(120,83),cv2.FONT_HERSHEY_SIMPLEX,1.2,(160,40,20),2)
        cv2.putText(source,'123456789',(20,118),cv2.FONT_HERSHEY_SIMPLEX,.8,(160,40,20),2)
        expanded=Detection(150,80,290,140,0,1)
        own=Detection(150,96,290,40,0,1);other=Detection(150,45,290,20,0,1)
        witness=Detection(130,107,100,24,0,.95)
        ink=colored_handwriting(source,expanded,own_strict=own,other_regions=[own,other],neural_support=witness)
        self.assertIsNotNone(ink)
        self.assertGreater(ink.center_y-ink.height/2,85)
        self.assertGreater(ink.width,130)

    def test_faint_connected_strokes_survive_and_printed_fringes_do_not(self):
        source=np.full((110,250,3),235,np.uint8)
        cv2.putText(source,'label',(5,55),cv2.FONT_HERSHEY_SIMPLEX,.7,(78,55,60),2)
        cv2.line(source,(150,30),(150,75),(145,118,124),3)
        cv2.line(source,(150,60),(150,75),(160,40,20),3)
        region=Detection(125,55,240,100,0,1)
        printed=Detection(45,45,85,35,0,.99)
        ink=colored_handwriting(source,region,printed_labels=[printed])
        self.assertIsNotNone(ink);self.assertGreater(ink.center_x-ink.width/2,130)
        self.assertLess(ink.center_y-ink.height/2,32)

    def test_neural_evidence_recovers_separate_faint_digit(self):
        source=np.full((100,160,3),235,np.uint8)
        cv2.putText(source,'6',(20,68),cv2.FONT_HERSHEY_SIMPLEX,1.4,(160,40,20),2)
        cv2.line(source,(75,33),(75,68),(145,118,124),3)
        region=Detection(80,50,150,90,0,1)
        support=Detection(50,50,80,50,0,.95)
        ink=colored_handwriting(source,region,neural_support=support)
        self.assertIsNotNone(ink);self.assertGreater(ink.center_x+ink.width/2,75)

    def test_checkbox_pen_does_not_become_text_in_adjacent_underline(self):
        source=np.full((100,250,3),235,np.uint8)
        cv2.line(source,(208,35),(222,49),(160,40,20),2)
        cv2.line(source,(208,49),(222,35),(160,40,20),2)
        square=Detection(215,42,28,28,0,.99)
        region=Detection(125,50,240,90,0,1)
        self.assertTrue(is_checkbox_mark(Detection(215,42,18,18,0,.9),[square]))
        self.assertFalse(is_checkbox_mark(Detection(110,42,120,25,0,.9),[square]))
        self.assertIsNone(colored_handwriting(source,region,excluded_regions=[square]))
        cv2.putText(source,'note',(20,48),cv2.FONT_HERSHEY_SIMPLEX,.65,(160,40,20),2)
        ink=colored_handwriting(source,region,excluded_regions=[square])
        self.assertIsNotNone(ink);self.assertLess(ink.center_x+ink.width/2,130)

    def test_upright_narrow_ink_does_not_rotate(self):
        box=box_from_points([[20,10],[35,10],[35,70],[20,70]])
        self.assertAlmostEqual(box.angle,0,places=4)
        self.assertAlmostEqual(box.width,15,places=3)
        self.assertAlmostEqual(box.height,60,places=3)

    def test_curved_header_keeps_closest_label_displacement(self):
        g=StructureGeometry({'outlines':[]},[],[],{})
        g.label_shifts=[(np.float32([100,100]),np.float32([-50,-60]))]+[(np.float32([100+i*30,400]),np.float32([0,0])) for i in range(5)]
        dx,dy=g.displacement(np.float32([100,100]))
        self.assertLess(dx,-45);self.assertLess(dy,-54)

    def test_small_letters_in_tall_cell_are_not_discarded(self):
        source=np.full((340,240,3),235,np.uint8)
        cv2.putText(source,'abcde',(20,90),cv2.FONT_HERSHEY_SIMPLEX,.5,(160,40,20),1)
        region=Detection(120,170,220,320,0,1)
        ink=colored_handwriting(source,region)
        self.assertIsNotNone(ink)
        self.assertGreater(ink.width,40)

    def test_expansion_does_not_steal_neighbour_line(self):
        source=np.full((140,240,3),235,np.uint8)
        cv2.putText(source,'upper',(30,42),cv2.FONT_HERSHEY_SIMPLEX,.7,(160,40,20),2)
        cv2.putText(source,'lower',(30,95),cv2.FONT_HERSHEY_SIMPLEX,.7,(160,40,20),2)
        expanded=Detection(120,70,220,130,0,1)
        own=Detection(120,91,220,25,0,1);other=Detection(120,42,220,25,0,1)
        ink=colored_handwriting(source,expanded,own_strict=own,other_regions=[own,other])
        self.assertIsNotNone(ink);self.assertGreater(ink.center_y,70)
        self.assertLess(ink.height,45)

if __name__=='__main__':unittest.main()
