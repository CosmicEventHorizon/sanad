import collections
import itertools
import math
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from ctc_prefix_decode import prefix_beam_decode


class CtcSequenceProbabilityTest(unittest.TestCase):
    def test_prior_applies_once_to_collapsed_sequence_not_each_frame(self):
        probabilities=np.float32([[.3,.5,.2],[.4,.35,.25],[.2,.5,.3]])
        prior=lambda tokens:.8*tokens.count(2)-.3*len(tokens)
        sequences=collections.defaultdict(float)
        for path in itertools.product(range(3),repeat=3):
            text=tuple(token for i,token in enumerate(path) if token and (i==0 or path[i-1]!=token))
            sequences[text]+=float(np.prod([probabilities[i,token] for i,token in enumerate(path)]))
        expected=max(sequences,key=lambda text:math.log(sequences[text])+prior(text))
        tokens,score=prefix_beam_decode(probabilities,beam_width=64,token_candidates=3,prefix_score=prior)
        self.assertEqual(tokens,expected)
        self.assertAlmostEqual(score,math.log(sequences[expected])+prior(expected),places=6)

    def test_sequence_sum_can_beat_greedy_path(self):
        probabilities=np.float32([[.6,.4],[.6,.4]])
        tokens,score=prefix_beam_decode(probabilities)
        self.assertEqual(tokens,(1,))
        self.assertAlmostEqual(math.exp(score),.64,places=6)

    def test_matches_exhaustive_ctc_path_enumeration(self):
        probabilities=np.float32([[.3,.5,.2],[.4,.35,.25],[.2,.5,.3]])
        sequences=collections.defaultdict(float)
        for path in itertools.product(range(3),repeat=3):
            text=tuple(token for i,token in enumerate(path) if token and (i==0 or path[i-1]!=token))
            sequences[text]+=float(np.prod([probabilities[i,token] for i,token in enumerate(path)]))
        tokens,score=prefix_beam_decode(probabilities,beam_width=64,token_candidates=3)
        self.assertEqual(tokens,max(sequences,key=sequences.get))
        self.assertAlmostEqual(math.exp(score),sequences[tokens],places=6)


if __name__=='__main__': unittest.main()
