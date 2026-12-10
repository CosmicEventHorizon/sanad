"""CTC sequence decoding with an optional open-string prefix scoring prior."""
import math
import numpy as np


def logadd(a,b):
    if a==-math.inf: return b
    if b==-math.inf: return a
    high=max(a,b)
    return high+math.log1p(math.exp(min(a,b)-high))


def prefix_beam_decode(probabilities,beam_width=8,token_candidates=8,prefix_score=None):
    prior=prefix_score or (lambda prefix:0.)
    beams={(): (0.,-math.inf)}
    for frame in probabilities:
        count=min(token_candidates,len(frame))
        candidates=set(int(x) for x in np.argpartition(frame,-count)[-count:]); candidates.add(0)
        logs={c:math.log(max(float(frame[c]),1e-30)) for c in candidates}
        next_beams={}
        def add(prefix,blank=-math.inf,nonblank=-math.inf):
            a,b=next_beams.get(prefix,(-math.inf,-math.inf))
            next_beams[prefix]=(logadd(a,blank),logadd(b,nonblank))
        for prefix,(blank,nonblank) in beams.items():
            total=logadd(blank,nonblank)
            add(prefix,blank=total+logs[0])
            for token in candidates:
                if token==0: continue
                probability=logs[token]
                if prefix and prefix[-1]==token:
                    add(prefix,nonblank=nonblank+probability)
                    add(prefix+(token,),nonblank=blank+probability)
                else: add(prefix+(token,),nonblank=total+probability)
        beams=dict(sorted(next_beams.items(),key=lambda item:logadd(*item[1])+prior(item[0]),reverse=True)[:beam_width])
    ranked=sorted(((prefix,logadd(*scores)+prior(prefix)) for prefix,scores in beams.items()),key=lambda item:item[1],reverse=True)
    return ranked[0] if ranked else ((),-math.inf)
