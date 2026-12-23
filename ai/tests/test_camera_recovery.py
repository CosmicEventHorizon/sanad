import sys,unittest
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from document_standardization import detect_page_quad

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

if __name__=='__main__':unittest.main()
