import sys
import unittest
from collections import Counter
from pathlib import Path

import cv2
import fitz
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from prepare_structure_training import outlines, camera, PDF, W, H
from prepare_pregnancy_label_training import warped_labels


class StructureTargetsTests(unittest.TestCase):
    def test_mother_history_has_all_nine_checkboxes_and_table_faces(self):
        with fitz.open(PDF) as doc:
            rows=outlines(doc[1])
        counts=Counter(k for k,_ in rows)
        self.assertEqual(9,counts[0]) # Consanguinity, desired, 5 VAT, rubella, HBV.
        self.assertEqual(91,counts[1])
        self.assertTrue(all(k in (0,1) for k,_ in rows))

    def test_isolated_panels_and_words_are_not_table_cells(self):
        doc=fitz.open();page=doc.new_page(width=595,height=842)
        page.draw_rect(fitz.Rect(30,30,550,170))
        page.insert_text((45,70),'O 0 CLOSED WORDS')
        page.draw_rect(fitz.Rect(45,100,53,108))
        page.draw_rect(fitz.Rect(50,240,250,320))
        page.draw_line(fitz.Point(150,240),fitz.Point(150,320))
        counts=Counter(k for k,_ in outlines(page))
        self.assertEqual({0:1,1:2},dict(counts))
        doc.close()

    def test_camera_matrix_tracks_visible_artwork(self):
        image=np.full((H,W,3),245,np.uint8)
        box=np.float32([[650,1000],[900,1000],[900,1250],[650,1250]])
        cv2.fillConvexPoly(image,box.astype(np.int32),(5,5,5))
        for normalized in [False,True]:
            output,matrix=camera(image,np.random.default_rng(42),normalized)
            center=cv2.perspectiveTransform(np.float32([[[775,1125]]]),matrix)[0,0]
            x,y=np.rint(center).astype(int)
            self.assertLess(output[y,x].mean(),130)
            h,w=output.shape[:2]
            transformed=warped_labels([(1,box)],matrix,w,h)
            self.assertEqual(1,len(transformed))
            np.testing.assert_allclose(transformed[0][1].mean(0)*[w,h],center,atol=2)


if __name__=='__main__':unittest.main()
