import sys
import unittest
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from handwritten_marks import recognize_mark


class HandwrittenMarksTests(unittest.TestCase):
    def test_slanted_dashes_are_not_sent_to_word_ocr(self):
        for shift in [-10,0,10]:
            image=np.full((48,70,3),245,np.uint8)
            cv2.line(image,(12,24-shift),(58,24+shift),(185,150,145),3)
            result=recognize_mark(image)
            self.assertIsNotNone(result)
            self.assertEqual('-',result[0])

    def test_letters_and_digits_remain_text_across_fonts(self):
        import string
        for font in range(8):
            for text in string.ascii_letters+string.digits:
                if text in 'xX':continue
                for color in [(150,40,20),(20,20,20)]:
                    image=np.full((80,160,3),240,np.uint8)
                    cv2.putText(image,text,(10,60),font,1.7,color,2)
                    self.assertIsNone(recognize_mark(image),(font,text,color))

    def test_skewed_cross_and_short_tick_arm_with_letter_negatives(self):
        for symbol in ['X','V']:
            image=np.full((70,80,3),240,np.uint8)
            if symbol=='X':
                cv2.line(image,(15,20),(65,42),(150,40,20),2)
                cv2.line(image,(28,58),(51,10),(150,40,20),2)
            else:
                cv2.line(image,(20,35),(28,53),(150,40,20),3)
                cv2.line(image,(28,53),(65,15),(150,40,20),3)
            result=recognize_mark(image);self.assertIsNotNone(result);self.assertEqual(result[0],symbol)
        for text in ['Y','T','P','K','A','N']:
            image=np.full((80,160,3),240,np.uint8)
            cv2.putText(image,text,(10,60),cv2.FONT_HERSHEY_SCRIPT_SIMPLEX,1.7,(150,40,20),2)
            self.assertIsNone(recognize_mark(image),text)

    def test_isolated_crosses_and_minus(self):
        for color in [(150,55,35),(20,20,20)]:
            for symbol in ['+','-','X']:
                a=np.full((64,80,3),(205,192,245),np.uint8)
                if symbol in ['+','-']:cv2.line(a,(20,32),(60,32),color,3)
                if symbol=='+':cv2.line(a,(40,12),(40,52),color,3)
                if symbol=='X':
                    cv2.line(a,(20,12),(60,52),color,3);cv2.line(a,(20,52),(60,12),color,3)
                result=recognize_mark(a)
                self.assertIsNotNone(result,(color,symbol))
                self.assertEqual(symbol,result[0])

    def test_word_and_empty_box_are_not_marks(self):
        a=np.full((64,210,3),240,np.uint8)
        cv2.putText(a,'Normal',(5,43),cv2.FONT_HERSHEY_SIMPLEX,1.2,(155,50,25),2)
        self.assertIsNone(recognize_mark(a))
        a[:]=240;cv2.rectangle(a,(20,10),(70,55),(10,10,10),2)
        self.assertIsNone(recognize_mark(a))


if __name__=='__main__':unittest.main()
