import sys,unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import prepare_rimes_word_crops as crops

class GoldAlignmentTests(unittest.TestCase):
    def setUp(self):
        crops.SYMS={'a':1,'b':2,' ':3}
        crops.READER=SimpleNamespace(characters=['','a','b',' '])

    def probabilities(self,path):
        values=np.full((len(path),4),.001,np.float32)
        values[np.arange(len(path)),path]=.997
        return values

    def test_space_times_bound_two_distinct_words(self):
        p=self.probabilities([0,1,1,0,3,0,2,2,0])
        times,confidence=crops.align(p,'a b')
        self.assertTrue(np.all(np.diff(times)>0))
        self.assertTrue(np.all(confidence>.99))
        words=crops.greedy_words(p)
        self.assertEqual([w['text'] for w in words],['a','b'])
        self.assertEqual(words[0]['after'],4)
        self.assertEqual(words[1]['before'],4)

    def test_repeated_letters_require_a_blank_boundary(self):
        p=self.probabilities([1,1,0,1,1,0,2,0])
        times,_=crops.align(p,'aab')
        self.assertLess(times[0],times[1])
        self.assertLess(times[1],times[2])
        self.assertEqual(crops.greedy_words(p)[0]['text'],'aab')

    def test_short_sequence_cannot_supply_more_gold_characters(self):
        self.assertIsNone(crops.align(self.probabilities([1,2]),'abab'))
