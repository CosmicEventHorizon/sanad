"""Open character n-gram prior trained only from training transcriptions.

This scores any string. It does not select from known field values or replace
recognized words with dictionary entries.
"""
import argparse
import collections
import functools
import hashlib
import json
import math
from pathlib import Path

BOS='\u0002'


class CharacterLanguageModel:
    def __init__(self,artifact):
        self.order=artifact['order']
        self.counts=artifact['counts']
        self.totals={context:sum(counts.values()) for context,counts in self.counts.items()}
        self.types={context:len(counts) for context,counts in self.counts.items()}
        self.alphabet=set(self.counts.get('',{}))

    @functools.lru_cache(maxsize=262144)
    def log_probability(self,context,character):
        character=character.lower(); context=context.lower()[-self.order+1:]
        def probability(context):
            counts=self.counts.get(context,{})
            total=self.totals.get(context,0); types=self.types.get(context,0)
            if not context:
                return (counts.get(character,0)+.25)/(total+.25*(len(self.alphabet)+1))
            if not total: return probability(context[1:])
            return counts.get(character,0)/(total+types)+types/(total+types)*probability(context[1:])
        return math.log(max(1e-7,probability(context)))

    def prefix_scorer(self,characters,weight):
        @functools.lru_cache(maxsize=32768)
        def score(prefix):
            if not prefix: return 0.
            previous=prefix[:-1]
            context=(BOS*(self.order-1)+''.join(characters[t] for t in previous).lower())[-self.order+1:]
            value=score(previous)
            for char in characters[prefix[-1]].lower():
                value+=weight*(self.log_probability(context,char)+1.5)
                context=(context+char)[-self.order+1:]
            return value
        return score


def main():
    p=argparse.ArgumentParser(); p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True); p.add_argument('--order',type=int,default=5)
    args=p.parse_args(); counts=collections.defaultdict(collections.Counter); groups=set(); texts=0
    for line in args.manifest.read_text().splitlines():
        row=json.loads(line)
        if row['split']!='train': continue
        text=row['text'].lower(); groups.add(row['group']); texts+=1
        padded=BOS*(args.order-1)+text
        for index in range(args.order-1,len(padded)):
            character=padded[index]
            for length in range(args.order):
                context=padded[index-length:index] if length else ''
                counts[context][character]+=1
    artifact={'order':args.order,'counts':dict(counts),'training_rows':texts,'training_groups':len(groups),
        'source_sha256':hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        'training_split_only':True,'closed_field_vocabulary':False}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(artifact,ensure_ascii=False))
    print(json.dumps({k:v for k,v in artifact.items() if k!='counts'}),flush=True)


if __name__=='__main__': main()
